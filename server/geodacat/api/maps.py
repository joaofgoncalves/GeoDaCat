"""Maps of the composer: the list, opening and saving."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from geodacat.api.organise import Change, outcome
from geodacat.api.services import OpenCatalogue
from geodacat.composer import store
from geodacat.composer.model import MapDocument
from geodacat.composer.store import MapEntry, OpenedMap, Saved
from geodacat.organise import changes

router = APIRouter(prefix="/api/maps", tags=["maps"])
Name = Field(min_length=1, max_length=store.LONGEST)


class NewMap(BaseModel):
    name: str = Name
    document: MapDocument = MapDocument()


class MapName(BaseModel):
    name: str = Name


class MapChanges(BaseModel):
    revision: int  # the one that the changes were made on
    document: MapDocument


class MadeMap(Change):
    uid: str
    name: str


@router.get("", operation_id="listMaps")
def list_maps(catalogue: OpenCatalogue) -> list[MapEntry]:
    with catalogue.read() as db:
        return store.listed(db)


@router.post("", operation_id="addMap", status_code=201)
def add_map(new: NewMap, catalogue: OpenCatalogue) -> MadeMap:
    name = store.checked_name(new.name)
    with catalogue.write() as db, changes.recorded(db, "map-made", name=name) as batch:
        uid = store.add(db, name, new.document)
    return MadeMap(uid=uid, name=name, changed=1, undo=batch.id)


@router.get("/{uid}", operation_id="getMap")
def get_map(uid: UUID, catalogue: OpenCatalogue) -> OpenedMap:
    with catalogue.read() as db:
        return store.opened(db, str(uid))


@router.put("/{uid}", operation_id="saveMap")
def save_map(uid: UUID, new: MapChanges, catalogue: OpenCatalogue) -> Saved:
    """Not a step in the list of changes: the composer saves by itself, all the time (ADR 15)."""
    with catalogue.write() as db:
        return store.save(db, str(uid), new.document, new.revision)


@router.patch("/{uid}", operation_id="renameMap")
def rename_map(uid: UUID, new: MapName, catalogue: OpenCatalogue) -> Change:
    name = store.checked_name(new.name)
    with catalogue.write() as db:
        old = store.find(db, str(uid))["name"]
        if old == name:
            return Change(changed=0, undo=None)
        with changes.recorded(db, "map-renamed", old=old, new=name) as batch:
            store.rename(db, str(uid), name)
    return outcome(1, batch)


@router.delete("/{uid}", operation_id="removeMap")
def remove_map(uid: UUID, catalogue: OpenCatalogue) -> Change:
    with catalogue.write() as db:
        name = store.find(db, str(uid))["name"]
        with changes.recorded(db, "map-removed", name=name) as batch:
            store.remove(db, str(uid))
    return outcome(1, batch)


@router.post("/{uid}/copy", operation_id="copyMap", status_code=201)
def copy_map(uid: UUID, catalogue: OpenCatalogue) -> MadeMap:
    with catalogue.write() as db:
        old = store.find(db, str(uid))["name"]
        with changes.recorded(db, "map-copied", name=old) as batch:
            made, name = store.copy(db, str(uid))
    return MadeMap(uid=made, name=name, changed=1, undo=batch.id)
