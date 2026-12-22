"""Tags, projects, own metadata and saved searches, and taking changes back."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from geodacat.api.security import who_may_change
from geodacat.api.services import OpenCatalogue, RunningCrawler, SearchEngine
from geodacat.organise import changes, edits, placing, projects, searches, tags
from geodacat.organise.selection import Selection
from geodacat.repair import apply as repairs
from geodacat.search.areas import BadArea
from geodacat.search.engine import Engine
from geodacat.search.query import Query as SearchQuery

router = APIRouter(prefix="/api", tags=["organise"])
Name = Field(min_length=1, max_length=200)


class Change(BaseModel):
    """What a change did. `undo` is the number to undo it with; None when nothing changed."""

    changed: int
    undo: int | None


class Tag(BaseModel):
    id: int
    name: str
    datasets: int


class TagChange(BaseModel):
    what: Selection
    add: list[str] = Field(default=[], max_length=50)
    remove: list[str] = Field(default=[], max_length=50)


class NewName(BaseModel):
    name: str = Name


class EditChange(BaseModel):
    what: Selection
    edit: edits.Edit = edits.Edit()
    add_tags: list[str] = Field(default=[], max_length=50)
    remove_tags: list[str] = Field(default=[], max_length=50)


class Project(BaseModel):
    id: int
    parent_id: int | None
    name: str
    description: str
    datasets: int  # each once, with those in the projects below
    maps: int  # also with those below


class NewProject(BaseModel):
    name: str = Name
    parent_id: int | None = None
    description: str = Field(default="", max_length=20_000)


class ProjectFromFolders(BaseModel):
    source: int
    folder: int | None = None
    parent_id: int | None = None
    levels: int | None = Field(default=None, ge=0, le=100)


class Made(Change):
    id: int


class ProjectItems(BaseModel):
    what: Selection
    action: Literal["add", "remove"]


class SearchToSave(BaseModel):
    name: str = Name
    query: SearchQuery
    view: searches.View = searches.View()


class SearchUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    query: SearchQuery | None = None
    view: searches.View = searches.View()


class SavedSearch(BaseModel):
    id: int
    name: str
    query: SearchQuery | None  # None when the folder or project it looks in is gone
    view: searches.View
    trail: list[str]
    datasets: int | None


class Step(BaseModel):
    """One change in the history."""

    id: int
    made_at: str
    what: str
    detail: dict[str, Any]
    undone_at: str | None


def outcome(changed: int, batch: changes.Batch) -> Change:
    return Change(changed=changed, undo=None if batch.is_empty else batch.id)


# ---------- tags ----------


@router.get("/tags", operation_id="listTags")
def list_tags(catalogue: OpenCatalogue) -> list[Tag]:
    with catalogue.read() as db:
        return [Tag(**row) for row in tags.listed(db)]


@router.post("/tags/among", operation_id="tagsAmong")
def tags_among(what: Selection, catalogue: OpenCatalogue, engine: SearchEngine) -> list[Tag]:
    """The tags of some datasets. `datasets` counts only these."""
    with catalogue.read() as db:
        return [Tag(**row) for row in tags.among(db, what.resolve(db, engine))]


def wake_for_texts(crawler: RunningCrawler) -> None:
    """The crawler writes the search texts of large changes."""
    crawler.wake()


@router.post("/tags/change", operation_id="changeTags")
def change_tags(
    wanted: TagChange, catalogue: OpenCatalogue, engine: SearchEngine, crawler: RunningCrawler
) -> Change:
    """Puts tags on datasets and takes others away. New tags are made on the way."""
    with catalogue.write() as db:
        ids = wanted.what.resolve(db, engine)
        with changes.recorded(db, "tags", add=wanted.add, remove=wanted.remove) as batch:
            changed = tags.change(db, ids, wanted.add, wanted.remove)
            count(db, batch, changed)
    wake_for_texts(crawler)
    return outcome(changed, batch)


def count(db: Any, batch: changes.Batch, number: int) -> None:
    db.execute(
        "UPDATE change_batch SET detail = json_set(detail, '$.count', ?) WHERE id = ?",
        (number, batch.id),
    )


def known_tag(db: Any, tag_id: int) -> str:
    row = db.execute("SELECT name FROM tag WHERE id = ?", (tag_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "This tag no longer exists.")
    return str(row[0])


@router.patch("/tags/{tag_id}", operation_id="renameTag")
def rename_tag(
    tag_id: int, new: NewName, catalogue: OpenCatalogue, crawler: RunningCrawler
) -> Change:
    """Renames a tag. With the name of another tag, both become one."""
    with catalogue.write() as db:
        old = known_tag(db, tag_id)
        with changes.recorded(db, "tag-renamed", old=old, new=new.name) as batch:
            tags.rename(db, tag_id, new.name)
    wake_for_texts(crawler)
    return outcome(1, batch)


@router.delete("/tags/{tag_id}", operation_id="removeTag")
def remove_tag(tag_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Change:
    with catalogue.write() as db:
        name = known_tag(db, tag_id)
        with changes.recorded(db, "tag-removed", name=name) as batch:
            tags.remove(db, tag_id)
    wake_for_texts(crawler)
    return outcome(1, batch)


# ---------- own metadata ----------


@router.post("/datasets/edit", operation_id="editDatasets")
def edit_datasets(
    wanted: EditChange, catalogue: OpenCatalogue, engine: SearchEngine, crawler: RunningCrawler
) -> Change:
    """Saves what a user says about datasets, and their tags, in one step. Only the fields that
    are given change."""
    fields = sorted(wanted.edit.model_fields_set)
    with catalogue.write() as db:
        ids = wanted.what.resolve(db, engine)
        what = "edit"
        if fields == ["aside"]:
            what = "set-aside" if wanted.edit.aside else "taken-back"
        add, remove = wanted.add_tags, wanted.remove_tags
        if not fields:
            what = "tags"
        with changes.recorded(db, what, fields=fields, add=add, remove=remove) as batch:
            changed = max(edits.change(db, ids, wanted.edit), tags.change(db, ids, add, remove))
            count(db, batch, changed)
    wake_for_texts(crawler)
    return outcome(changed, batch)


# ---------- places ----------


class PlaceChange(BaseModel):
    """Either a coordinate system or an area. Neither: back to what the file says."""

    what: Selection
    crs: str | None = Field(default=None, max_length=10_000)
    ring: list[tuple[float, float]] | None = Field(default=None, max_length=500)


@router.post("/datasets/place", operation_id="placeDatasets")
def place_datasets(
    wanted: PlaceChange, catalogue: OpenCatalogue, engine: SearchEngine, crawler: RunningCrawler
) -> Change:
    """Says where data lies that does not say so itself. Data that does is left alone."""
    with catalogue.write() as db:
        ids = wanted.what.resolve(db, engine)
        with changes.recorded(db, "place", crs=wanted.crs) as batch:
            changed = placing.put(db, ids, wanted.crs, wanted.ring)
            count(db, batch, changed)
    crawler.wake()
    return outcome(changed, batch)


@router.get("/crs", operation_id="findCrs")
def find_crs(text: Annotated[str, Query(max_length=100)]) -> list[placing.CoordinateSystem]:
    """Coordinate systems by EPSG code or name."""
    return placing.search(text)


@router.get("/datasets/{uid}/crs", operation_id="suggestCrs")
def suggest_crs(uid: UUID, catalogue: OpenCatalogue) -> list[placing.CoordinateSystem]:
    """Coordinate systems that make sense of the coordinates of this dataset."""
    with catalogue.read() as db:
        row = db.execute("SELECT id FROM dataset WHERE uid = ?", (str(uid),)).fetchone()
        if row is None:
            raise HTTPException(404, "This dataset is no longer in the catalogue.")
        return placing.suggest(db, row["id"])


# ---------- projects ----------


@router.get("/projects", operation_id="listProjects")
def list_projects(catalogue: OpenCatalogue) -> list[Project]:
    with catalogue.read() as db:
        return [Project(**row) for row in projects.listed(db)]


@router.post("/projects", operation_id="addProject", status_code=201)
def add_project(new: NewProject, catalogue: OpenCatalogue) -> Made:
    with catalogue.write() as db, changes.recorded(db, "project-made", name=new.name) as batch:
        number = projects.add(db, new.name, new.parent_id, new.description)
    return Made(id=number, changed=1, undo=batch.id)


@router.post("/projects/from-folders", operation_id="projectFromFolders", status_code=201)
def project_from_folders(wanted: ProjectFromFolders, catalogue: OpenCatalogue) -> Made:
    """Makes projects in the shape of folders, with the datasets that lie there now."""
    with catalogue.write() as db, changes.recorded(db, "project-from-folders") as batch:
        number = projects.from_folders(
            db, wanted.source, wanted.folder, wanted.parent_id, wanted.levels
        )
        name = projects.trail(db, number)[-1]
        changed = len(projects.members(db, number))
        db.execute(
            "UPDATE change_batch SET detail = json_object('name', ?, 'count', ?) WHERE id = ?",
            (name, changed, batch.id),
        )
    return Made(id=number, changed=changed, undo=batch.id)


@router.put("/projects/{project_id}", operation_id="changeProject")
def change_project(project_id: int, new: NewProject, catalogue: OpenCatalogue) -> Change:
    with (
        catalogue.write() as db,
        changes.recorded(db, "project-changed", name=new.name) as batch,
    ):
        projects.change(db, project_id, new.name, new.parent_id, new.description)
    return outcome(1, batch)


@router.delete("/projects/{project_id}", operation_id="removeProject")
def remove_project(project_id: int, catalogue: OpenCatalogue) -> Change:
    """Removes a project and those below it. Datasets and maps stay in the catalogue."""
    with catalogue.write() as db:
        projects.check(db, project_id)
        name = projects.trail(db, project_id)[-1]
        with changes.recorded(db, "project-removed", name=name) as batch:
            projects.remove(db, project_id)
    return outcome(1, batch)


@router.post("/projects/{project_id}/items", operation_id="changeProjectItems")
def change_project_items(
    project_id: int, wanted: ProjectItems, catalogue: OpenCatalogue, engine: SearchEngine
) -> Change:
    """Puts datasets into a project, or takes them out of it and the projects below."""
    adds = wanted.action == "add"
    with catalogue.write() as db:
        projects.check(db, project_id)
        name = projects.trail(db, project_id)[-1]
        ids = wanted.what.resolve(db, engine)
        what = "project-add" if adds else "project-take-out"
        with changes.recorded(db, what, name=name) as batch:
            work = projects.put_in if adds else projects.take_out
            changed = work(db, project_id, ids)
            count(db, batch, changed)
    return outcome(changed, batch)


# ---------- saved searches ----------


@router.get("/searches", operation_id="listSearches")
def list_searches(catalogue: OpenCatalogue, engine: SearchEngine) -> list[SavedSearch]:
    with catalogue.read() as db:
        return [
            SavedSearch(**row, datasets=matches(db, engine, row["query"]))
            for row in searches.listed(db)
        ]


def matches(db: Any, engine: Engine, query: SearchQuery | None) -> int | None:
    if query is None:
        return None
    try:
        return int(engine.search(db, query).matches.sum())
    except BadArea:  # the dataset whose area it uses is gone
        return None


@router.post("/searches", operation_id="saveSearch", status_code=201)
def save_search(new: SearchToSave, catalogue: OpenCatalogue) -> Made:
    with catalogue.write() as db, changes.recorded(db, "search-saved", name=new.name) as batch:
        number = searches.add(db, new.name, new.query, new.view)
    return Made(id=number, changed=1, undo=batch.id)


def known_search(db: Any, number: int) -> str:
    row = db.execute("SELECT name FROM saved_search WHERE id = ?", (number,)).fetchone()
    if row is None:
        raise HTTPException(404, "This search no longer exists.")
    return str(row[0])


@router.patch("/searches/{number}", operation_id="changeSearch")
def change_search(number: int, new: SearchUpdate, catalogue: OpenCatalogue) -> Change:
    """Renames a saved search, or lets it look for something else."""
    with catalogue.write() as db:
        name = known_search(db, number)
        with changes.recorded(db, "search-changed", name=new.name or name) as batch:
            if new.name is not None:
                searches.rename(db, number, new.name)
            if new.query is not None:
                searches.replace(db, number, new.query, new.view)
    return outcome(1, batch)


@router.delete("/searches/{number}", operation_id="removeSearch")
def remove_search(number: int, catalogue: OpenCatalogue) -> Change:
    with catalogue.write() as db:
        name = known_search(db, number)
        with changes.recorded(db, "search-removed", name=name) as batch:
            db.execute("DELETE FROM saved_search WHERE id = ?", (number,))
    return outcome(1, batch)


# ---------- taking back ----------


@router.get("/changes", operation_id="listChanges")
def list_changes(catalogue: OpenCatalogue) -> list[Step]:
    """The last steps that can be undone, newest first."""
    with catalogue.read() as db:
        return [Step(**row) for row in changes.recent(db)]


@router.post("/changes/{batch_id}/undo", operation_id="undoChange", status_code=204,
             dependencies=[Depends(who_may_change)])  # fmt: skip
def undo_change(batch_id: int, catalogue: OpenCatalogue, crawler: RunningCrawler) -> None:
    with catalogue.write() as db:
        what = changes.open_batch(db, batch_id)["what"]
        if what in repairs.KINDS:
            to_scan = repairs.undo(db, batch_id)
        else:
            changes.undo(db, batch_id)
            to_scan = []
    for source in to_scan:
        crawler.request(source)
    crawler.wake()
