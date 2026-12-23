"""Tags, own metadata, projects and saved searches through the API, each with its way back."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from api_helpers import BASE, GUEST, HOST, Scanned, wait_for, wait_until_idle
from fastapi.testclient import TestClient

from geodacat.api.app import create_app
from geodacat.config import Settings


class Desk(Scanned):
    """A catalogue of its own for each test, which it may change."""

    def send(self, method: str, address: str, status: int = 200, **body: Any) -> Any:
        answer = self.client.request(method, f"/api/{address}", json=body or None)
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def uid(self, name: str) -> str:
        return str(self.item(name)["uid"])

    def names(self, **query: Any) -> list[str]:
        return [item["name"] for item in self.search(**query)["items"]]

    def tag(self, add: list[str], *names: str, remove: list[str] | None = None) -> Any:
        what = {"uids": [self.uid(name) for name in names]}
        return self.send("POST", "tags/change", what=what, add=add, remove=remove or [])

    def undo(self, change: Any, status: int = 204) -> Any:
        return self.send("POST", f"changes/{change['undo']}/undo", status)


@pytest.fixture(scope="module")
def filled(demo: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The catalogue of the demo data, to be copied for each test."""
    ours = tmp_path_factory.mktemp("filled")
    settings = Settings(data_dir=ours, web_dir=ours)
    settings.create_folders()
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(demo)}).json()["id"]
        wait_until_idle(client, source)
    return ours


@pytest.fixture
def desk(filled: Path, demo: Path, tmp_path: Path) -> Iterator[Desk]:
    shutil.copytree(filled, tmp_path / "ours")
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.get("/api/sources").json()[0]
        yield Desk(client, demo, source)


def facet(desk: Desk, name: str, **query: Any) -> dict[str, int]:
    values = desk.search(facets=True, **query)["facets"][name]
    return {value["value"]: value["count"] for value in values}


def test_tags_filter_count_and_are_found_by_words(desk: Desk) -> None:
    all_names = desk.names()
    first, second, third = all_names[:3]
    assert facet(desk, "tag") == {}
    done = desk.tag(["Câmara", "to check"], first, second)
    assert done["changed"] == 2
    assert desk.tag(["câmara"], first)["undo"] is None  # it has it already, whatever the capitals
    desk.tag(["to check"], third)
    both: dict[str, Any] = {"uids": [desk.uid(second), desk.uid(third)]}
    among = desk.send("POST", "tags/among", **both)
    assert {t["name"]: t["datasets"] for t in among} == {"Câmara": 1, "to check": 2}

    assert facet(desk, "tag") == {"to check": 3, "Câmara": 2, "": len(all_names) - 3}
    assert desk.names(choices={"tag": ["Câmara"]}) == [first, second]
    assert desk.names(choices={"tag": ["", "Câmara"]}) == sorted(
        set(all_names) - {third}, key=all_names.index
    )
    assert set(desk.names(text="camara about:check")) >= {first, second}
    assert desk.item(first)["tags"] == ["Câmara", "to check"]

    desk.undo(done)  # the later step only touched another dataset
    assert desk.names(choices={"tag": ["Câmara"]}) == []
    assert desk.names(choices={"tag": ["to check"]}) == [third]


def test_all_results_are_tagged_without_naming_them(desk: Desk) -> None:
    query: dict[str, Any] = {"choices": {"kind": ["raster"]}}
    rasters = desk.search(**query)["total"]
    done = desk.send("POST", "tags/change", what={"query": query}, add=["raster data"])
    assert done["changed"] == rasters > 1
    assert facet(desk, "tag")["raster data"] == rasters


def test_tags_are_renamed_joined_and_removed(desk: Desk) -> None:
    first, second = desk.names()[:2]
    desk.tag(["agua"], first)
    desk.tag(["water", "agua"], second)
    desk.send("POST", "searches", 201, name="Wet", query={"choices": {"tag": ["agua"]}})
    tags = {tag["name"]: tag for tag in desk.get("tags")}
    joined = desk.send("PATCH", f"tags/{tags['agua']['id']}", name="Water")
    assert desk.get("tags") == [{"id": tags["water"]["id"], "name": "water", "datasets": 2}]
    assert desk.get("searches")[0]["query"]["choices"]["tag"] == ["water"]
    assert desk.get("searches")[0]["datasets"] == 2

    desk.undo(joined)
    assert {t["name"]: t["datasets"] for t in desk.get("tags")} == {"agua": 2, "water": 1}
    assert desk.get("searches")[0]["query"]["choices"]["tag"] == ["agua"]
    removed = desk.send("DELETE", f"tags/{tags['agua']['id']}")
    assert desk.item(first)["tags"] == []
    desk.undo(removed)
    assert desk.item(first)["tags"] == ["agua"]
    assert desk.names(text="agua")[0] in (first, second)


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_tags_need_a_name(desk: Desk, name: str) -> None:
    body = {"what": {"uids": [desk.uid(desk.names()[0])]}, "add": [name]}
    assert "tag" in desk.send("POST", "tags/change", 400, **body)["detail"]


def test_own_words_take_the_place_of_the_recognised_ones(desk: Desk) -> None:
    name = next(i["name"] for i in desk.search()["items"] if i["theme"] and i["year"])
    uid, before = desk.uid(name), desk.item(name)
    edit = {"title": "Zona ribeirinha", "theme": "Own theme", "dated": "1998-06",
            "description": "Measured on foot", "link": "https://example.org/x"}  # fmt: skip
    done = desk.send("POST", "datasets/edit", what={"uids": [uid]}, edit=edit)
    found = desk.get(f"datasets/{uid}")
    assert (found["title"], found["theme"], found["year"]) == ("Zona ribeirinha", "Own theme", 1998)
    assert (found["scanned_theme"], found["scanned_dated"]) == (before["theme"], before["dated"])
    assert found["dated"] == "1998-06"
    assert found["year_from"] is None
    assert found["own"] == edit | {"credit": None, "licence": None, "aside": None}
    assert desk.names(text="ribeirinha") == desk.names(text='"on foot"') == [name]
    assert facet(desk, "theme")["Own theme"] == 1
    assert desk.names(choices={"year_from": 1998, "year_to": 1998}) == [name]
    month = {"day_from": "1998-06-01", "day_to": "1998-06-30"}
    assert desk.names(choices=month) == [name]
    assert desk.names()[-1] == name  # sorted by the name that is shown

    # "None" is an answer too, and an emptied title brings the scanned one back.
    cleared = {"theme": "", "dated": "", "title": ""}
    desk.send("POST", "datasets/edit", what={"uids": [uid]}, edit=cleared)
    found = desk.get(f"datasets/{uid}")
    assert (found["title"], found["theme"], found["year"]) == (None, None, None)
    assert found["own"]["description"] == "Measured on foot"
    assert "later step" in desk.undo(done, 409)["detail"]
    for step in desk.get("changes"):
        desk.undo({"undo": step["id"]})
    assert desk.item(name) == before


@pytest.mark.parametrize(
    "edit",
    [
        {"link": "javascript:alert(1)"},
        {"dated": "0077"},
        {"dated": "9000"},
        {"dated": "2005-02-30"},
        {"dated": "soon"},
        {"name": "x"},
    ],
)
def test_bad_edits_are_refused(desk: Desk, edit: dict[str, Any]) -> None:
    uid = desk.uid(desk.names()[0])
    desk.send("POST", "datasets/edit", 422, what={"uids": [uid]}, edit=edit)


def test_projects_are_a_tree_that_searches_look_into(desk: Desk) -> None:
    first, second, third = desk.names()[:3]
    flood = desk.send("POST", "projects", 201, name="Flood study")["id"]
    maps = desk.send("POST", "projects", 201, name="Maps", parent_id=flood)["id"]
    add: dict[str, Any] = {"action": "add"}
    desk.send("POST", f"projects/{flood}/items", what={"uids": [desk.uid(first)]}, **add)
    both = {"uids": [desk.uid(first), desk.uid(second)]}
    assert desk.send("POST", f"projects/{maps}/items", what=both, **add)["changed"] == 2
    counts = {p["name"]: p["datasets"] for p in desk.get("projects")}
    assert counts == {"Flood study": 2, "Maps": 2}  # the same dataset counts once
    assert desk.names(project=flood) == desk.names(project=maps) == [first, second]
    trails = [p["trail"] for p in desk.get(f"datasets/{desk.uid(first)}")["projects"]]
    assert trails == [["Flood study"], ["Flood study", "Maps"]]

    out = desk.send("POST", f"projects/{flood}/items", what=both, action="remove")
    assert out["changed"] == 2
    assert desk.names(project=flood) == []
    desk.undo(out)

    move: dict[str, Any] = {"name": "Maps", "parent_id": maps}
    assert "itself" in desk.send("PUT", f"projects/{flood}", 400, **move)["detail"]
    assert "already" in desk.send("POST", "projects", 400, name="flood STUDY")["detail"]
    removed = desk.send("DELETE", f"projects/{flood}")
    assert desk.get("projects") == []
    desk.undo(removed)
    assert {p["name"]: p["datasets"] for p in desk.get("projects")} == counts
    assert third not in desk.names(project=flood)


def test_projects_in_the_shape_of_folders(desk: Desk) -> None:
    source = desk.source["id"]
    made = desk.send("POST", "projects/from-folders", 201, source=source)
    everything = desk.search()["total"]
    tree = {p["id"]: p for p in desk.get("projects")}
    assert tree[made["id"]]["name"] == desk.source["name"]
    assert tree[made["id"]]["datasets"] == everything == made["changed"]
    top = {p["name"] for p in tree.values() if p["parent_id"] == made["id"]}
    folders = {f["name"] for f in desk.get(f"sources/{source}/folders") if f["datasets"]}
    assert top == folders != set()
    desk.undo(made)
    flat = desk.send("POST", "projects/from-folders", 201, source=source, levels=0)
    assert [p["datasets"] for p in desk.get("projects")] == [everything]
    desk.undo(flat)
    assert desk.get("projects") == []


def test_a_saved_search_follows_the_catalogue(desk: Desk) -> None:
    query = {"source": desk.source["id"], "choices": {"kind": ["vector"]}, "text": ""}
    view = {"sort": "size", "descending": True, "area_name": "Évora"}
    number = desk.send("POST", "searches", 201, name="Vectors", query=query, view=view)["id"]
    (saved,) = desk.get("searches")
    assert saved["datasets"] == desk.search(**query)["total"] > 0
    assert saved["view"] == view | {"follow": False}
    assert saved["trail"] == [desk.source["name"]]
    assert saved["query"]["source"] == desk.source["id"]
    rasters = {"choices": {"kind": ["raster"]}}
    desk.send("PATCH", f"searches/{number}", name="Rasters", query=rasters)
    (saved,) = desk.get("searches")
    assert (saved["name"], saved["trail"]) == ("Rasters", [])

    folder = desk.send("POST", "projects", 201, name="Short-lived")
    desk.send("POST", "searches", 201, name="In a project", query={"project": folder["id"]})
    desk.undo(folder)
    gone = next(s for s in desk.get("searches") if s["name"] == "In a project")
    assert (gone["query"], gone["datasets"]) == (None, None)


def test_tags_outlive_a_rescan_and_leave_with_the_source(desk: Desk) -> None:
    name = desk.names()[0]
    change = desk.tag(["kept"], name)
    desk.client.post(f"/api/sources/{desk.source['id']}/scan")
    wait_until_idle(desk.client, desk.source["id"])
    assert desk.item(name)["tags"] == ["kept"]
    desk.client.delete(f"/api/sources/{desk.source['id']}")
    assert desk.get("tags") == [{"id": 1, "name": "kept", "datasets": 0}]
    # Another dataset may get the number that this one had. It must not get the tag.
    desk.undo(change)
    assert desk.get("tags") == []


def test_ids_of_a_range_of_results(desk: Desk) -> None:
    uids = [item["uid"] for item in desk.search(sort="size")["items"]]
    found = desk.send("POST", "search/uids", query={}, sort="size", offset=2, limit=3)
    assert found == uids[2:5]


def test_everything_but_a_few(desk: Desk) -> None:
    uids = [item["uid"] for item in desk.search()["items"]]
    all_but_two = {"query": {}, "without": uids[:2]}
    desk.send("POST", "tags/change", what=all_but_two, add=["rest"])
    assert desk.get("tags")[0]["datasets"] == len(uids) - 2
    left = desk.send("POST", "search", among=all_but_two)
    assert [item["uid"] for item in left["items"]] == uids[2:] and left["total"] == len(uids) - 2
    # Those that were picked, in the order of the results, wherever they stand in them.
    few = desk.send("POST", "search", among={"uids": [uids[-1], uids[0]]}, limit=1)
    assert [item["uid"] for item in few["items"]] == uids[:1] and few["total"] == 2


def test_another_computer_changes_only_when_it_may(desk: Desk) -> None:
    desk.client.patch("/api/network", json={"changes_from_host_only": True})
    app = desk.client.app
    guest = TestClient(app, base_url=BASE, client=GUEST)
    uids = [desk.uid(desk.names()[0])]
    assert guest.post("/api/search/uids", json={}).status_code == 200
    tag = guest.post("/api/tags/change", json={"what": {"uids": uids}, "add": ["x"]})
    assert tag.status_code == 403
    assert guest.post("/api/changes/1/undo").status_code == 403
    assert guest.get("/api/backups").status_code == 403
    desk.client.patch("/api/network", json={"changes_from_host_only": False})
    assert guest.post("/api/tags/change", json={"what": {"uids": uids}, "add": ["x"]}).is_success
    assert guest.get("/api/backups").status_code == 403


def test_many_texts_are_written_by_the_crawler(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    from geodacat.catalog import indexing

    monkeypatch.setattr(indexing, "AT_ONCE", 0)
    name = desk.names()[0]
    desk.tag(["quetzal"], name)
    wait_for(lambda: desk.names(text="quetzal") == [name], 10)


def test_repair_through_the_interface(demo: Path, tmp_path: Path) -> None:
    work, new = tmp_path / "Data", tmp_path / "Moved"
    shutil.copytree(demo, work)
    settings = Settings(data_dir=tmp_path / "ours", web_dir=tmp_path)
    settings.create_folders()

    def trial(client: TestClient, **wanted: Any) -> Any:
        started = client.post("/api/repair/trials", json=wanted)
        assert started.status_code == 202, started.text
        address = f"/api/repair/trials/{started.json()['id']}"
        return wait_for(lambda: (a := client.get(address).json())["state"] != "looking" and a)

    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        source = client.post("/api/sources", json={"path": str(work)}).json()["id"]
        wait_until_idle(client, source)
        desk = Desk(client, work, {"id": source})
        before = desk.names()
        desk.tag(["kept"], before[0])
        new.mkdir()
        moved = [path for path in work.iterdir() if path.is_dir()]
        for folder in moved:
            shutil.move(folder, new / folder.name)
        client.post(f"/api/sources/{source}/scan", params={"accept_missing": True})
        found = wait_until_idle(client, source)
        assert found["missing"] > 1

        assert (
            trial(client, kind="files", folder=str(tmp_path / "nowhere at all"))["state"]
            == "failed"
        )
        answer = trial(client, kind="files", source=source, folder=str(new))
        files = answer["files"]
        assert files["adds_source"] is True
        assert files["levels"]["certain"] == found["missing"] == len(files["pairs"])
        assert files["moves"][0] == {"old": str(work), "new": str(new), "files": found["missing"]}
        done = desk.send("POST", f"repair/trials/{answer['id']}/apply", levels=["certain"])
        assert done["changed"] == found["missing"]
        for entry in client.get("/api/sources").json():
            wait_until_idle(client, entry["id"])
        assert desk.names() == before
        assert len(client.get("/api/sources").json()) == 2
        assert desk.item(before[0])["tags"] == ["kept"]
        assert client.get(f"/api/repair/trials/{answer['id']}").status_code == 404

        desk.undo(done)
        (entry,) = client.get("/api/sources").json()
        assert entry["missing"] == found["missing"]

        near = desk.send("POST", "repair/files", asset=files["pairs"][0]["asset"], folder=str(new))
        assert isinstance(near, list)

        # The rest goes after it, and then the source itself.
        for path in list(work.iterdir()):
            shutil.move(path, new / path.name)
        answer = trial(client, kind="source", source=source, folder=str(new))
        assert answer["source"]["lost"] == 0
        desk.send("POST", f"repair/trials/{answer['id']}/apply")
        entry = wait_until_idle(client, source)
        assert (entry["path"], entry["missing"]) == (str(new), 0)
        assert desk.names() == before


def test_guests_cannot_send_us_to_a_server_on_the_internet(client: TestClient) -> None:
    guest = TestClient(client.app, base_url=BASE, client=GUEST)
    wanted = {"kind": "files", "folder": "\\\\files.example.com\\x"}
    assert guest.post("/api/repair/trials", json=wanted).status_code == 400


def test_words_teach_themes_and_can_be_taken_back(desk: Desk) -> None:
    roads = desk.item("Roads")
    assert (roads["theme"], roads["theme_certainty"]) == ("Transport", "stated")
    details = desk.send("GET", f"datasets/{roads['uid']}")
    assert {"where": "name", "word": "roads"} in details["theme_why"]["because"]

    # What could others like it be recognised by?
    what = {"uids": [roads["uid"]]}
    assert desk.send("POST", "themes/suggestions", uids=what["uids"]) == [
        {"word": "roads", "among": 1, "everywhere": 1}
    ]
    taught = desk.send("POST", "themes/words", words=["Roads"], theme="Evacuation")
    assert taught["changed"] == 1
    wait_for(lambda: desk.item("Roads")["theme"] == "Evacuation")
    assert desk.item("Roads")["theme_certainty"] == "taught"
    own = desk.send("GET", "themes")["own"]
    assert own == [{"word": "roads", "shown": "Roads", "theme": "Evacuation"}]
    assert desk.send("GET", "changes")[0]["what"] == "theme-words"
    # The same again is no change, and a word that is too short is refused.
    assert desk.send("POST", "themes/words", words=["roads"], theme="Evacuation")["undo"] is None
    desk.send("POST", "themes/words", 400, words=["7"], theme="Water")

    # A choice for one dataset counts more than any word.
    desk.send("POST", "datasets/edit", what=what, edit={"theme": "Boundaries"})
    assert desk.item("Roads")["theme_certainty"] == "yours"
    desk.send("POST", "datasets/edit", what=what, edit={"theme": None})

    gone = desk.send("DELETE", "themes/words/roads")
    wait_for(lambda: desk.item("Roads")["theme"] == "Transport")
    desk.undo(gone)
    wait_for(lambda: desk.item("Roads")["theme"] == "Evacuation")


def test_a_guest_who_may_not_change_cannot_teach(desk: Desk) -> None:
    listed = desk.send("GET", "themes")["themes"]
    assert len(listed) == 20 and all(theme["known"] for theme in listed)


def test_undoing_out_of_order_harms_nothing(desk: Desk) -> None:
    """Steps that do not touch the same things may be undone in any order."""

    def project(name: str, parent: int | None = None) -> Any:
        return desk.send("POST", "projects", 201, name=name, parent_id=parent)

    def names() -> dict[str, int | None]:
        return {p["name"]: p["parent_id"] for p in desk.send("GET", "projects")}

    upper = project("Upper")["id"]
    lower = project("Lower", upper)["id"]
    out = desk.send("PUT", f"projects/{lower}", name="Lower", parent_id=None)
    into = desk.send("PUT", f"projects/{upper}", name="Upper", parent_id=lower)
    assert "into the other" in desk.undo(out, 409)["detail"]
    assert names() == {"Upper": lower, "Lower": None}
    desk.undo(into)
    desk.undo(out)
    assert names() == {"Upper": None, "Lower": upper}

    # The number of a tag that is gone is not given to another one.
    desk.tag(["Water"], "Roads")
    number = desk.send("GET", "tags")[0]["id"]
    gone = desk.send("DELETE", f"tags/{number}")
    other = next(n for n in desk.names() if n not in ("Roads", "Parcels"))
    forest = desk.tag(["Forest"], other)
    desk.tag(["Forest"], "Parcels")
    desk.undo(gone)
    desk.undo(forest)
    assert desk.names(choices={"tag": ["Water"]}) == ["Roads"]
    assert desk.names(choices={"tag": ["Forest"]}) == ["Parcels"]

    # The name was taken meanwhile.
    gone = desk.send("DELETE", f"tags/{number}")
    desk.tag(["water"], "Parcels")
    assert "called Water now" in desk.undo(gone, 409)["detail"]


def test_words_in_scripts_without_spaces(desk: Desk) -> None:
    what = {"uids": [desk.uid("Roads")]}
    desk.send("POST", "datasets/edit", what=what, edit={"title": "北京市地图2020"})
    for text in ("地图", "图", "北京", "市地"):
        assert desk.names(text=text) == ["Roads"], text
    assert desk.names(text="地北") == []
    assert "Roads" not in desk.names(text="-地图")


def test_tags_and_other_fields_are_one_step(scanned: Scanned) -> None:
    uids = [scanned.item(name)["uid"] for name in ("Roads", "Parcels")]
    what = {"uids": uids}
    first = scanned.client.post("/api/tags/change", json={"what": what, "add": ["old"]}).json()
    body = {
        "what": what, "edit": {"credit": "Town hall"}, "add_tags": ["2024", "checked"],
        "remove_tags": ["Old"],
    }  # fmt: skip
    done = scanned.client.post("/api/datasets/edit", json=body).json()
    assert done["changed"] == 2
    found = scanned.get(f"datasets/{uids[0]}")
    assert (found["tags"], found["own"]["credit"]) == (["2024", "checked"], "Town hall")
    assert scanned.client.post(f"/api/changes/{done['undo']}/undo").status_code == 204
    found = scanned.get(f"datasets/{uids[0]}")
    assert (found["tags"], found["own"]["credit"]) == (["old"], None)
    only = scanned.client.post(
        "/api/datasets/edit", json={"what": what, "add_tags": ["OLD", "x"]}
    ).json()
    assert scanned.get("changes")[0]["what"] == "tags"
    for step in (only, first):
        assert scanned.client.post(f"/api/changes/{step['undo']}/undo").status_code == 204
