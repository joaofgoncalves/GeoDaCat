"""A database as a source. The parts without a server always run. The others need PostgreSQL: give
the folder of its programs as GEODACAT_TEST_POSTGRES. They start a server of their own, which only
listens on this computer, and play PostGIS with two views of the same names."""

import os
import secrets as random
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from api_helpers import BASE, GUEST, HOST, Scanned, wait_for, wait_until_idle
from fastapi.testclient import TestClient

from geodacat import secrets
from geodacat.__main__ import main
from geodacat.api.app import create_app
from geodacat.catalog.database import Catalogue
from geodacat.catalog.uses import table_in_database
from geodacat.config import Settings
from geodacat.crawl import scan
from geodacat.databases import Address, is_database, joined, split
from geodacat.errors import Refused

PROGRAMS = os.environ.get("GEODACAT_TEST_POSTGRES", "")
needs_server = pytest.mark.skipif(not PROGRAMS, reason="GEODACAT_TEST_POSTGRES is not set")


def test_addresses_hold_everything_but_the_password() -> None:
    at = Address.checked("DB.example.org ", 5433, "gis data", "me@work")
    assert str(at) == "postgresql://me%40work@db.example.org:5433/gis%20data"
    assert Address.parse(str(at)) == at
    table = joined(str(at), "public/roads")
    assert split(table) == (str(at), "public", "roads")
    assert is_database(table)
    assert not is_database(r"D:\GIS")


@pytest.mark.parametrize("host", ["", "a b", "x;y", "http://x", "me@x", "x/y"])
def test_odd_servers_are_refused(host: str) -> None:
    with pytest.raises(Refused):
        Address.checked(host, 5432, "gis", "me")


def test_windows_keeps_the_password() -> None:
    address, password = f"postgresql://test@localhost/{random.token_hex(6)}", "pá$$ 'word' 漢"
    assert secrets.load(address) is None
    secrets.save(address, password)
    try:
        assert secrets.load(address) == password
        secrets.save(address, "")
        assert secrets.load(address) == ""
    finally:
        secrets.forget(address)
    assert secrets.load(address) is None


def test_only_the_host_adds_databases(client: TestClient) -> None:
    body = {"host": "localhost", "port": 1, "database": "x", "user": "x", "password": "geheim"}
    guest = TestClient(client.app, base_url=BASE, client=GUEST)
    assert guest.post("/api/sources/database", json=body).status_code == 403
    answer = client.post("/api/sources/database", json=body)
    assert answer.status_code == 400
    assert answer.json()["detail"] == "No PostgreSQL server answers at localhost, port 1."
    assert "geheim" not in answer.text
    assert client.get("/api/sources").json() == []


def test_views_are_read_once_a_day(monkeypatch: pytest.MonkeyPatch) -> None:
    table = {"oid": 1, "file": 2, "changes": "3", "columns": "x", "shapes": "geom", "kind": "r"}

    def signatures(kind: str) -> list[str]:
        found = []
        for day in ("2026-12-20T08:00", "2026-12-20T09:00", "2026-12-21T08:00"):
            monkeypatch.setattr(scan, "now", lambda day=day: day)
            found.append(scan.signature_of_table({**table, "kind": kind}))
        return found

    assert len(set(signatures("r"))) == 1
    first, later, next_day = signatures("v")
    assert first == later != next_day


SETUP = """
CREATE TABLE spatial_ref_sys (srid int primary key, auth_name text, auth_srid int, srtext text,
                              proj4text text);
INSERT INTO spatial_ref_sys VALUES (4326, 'EPSG', 4326, '', '');
CREATE SCHEMA town;
CREATE TABLE town.roads (id serial primary key, name text, wkb_geometry bytea);
CREATE TABLE town.trees (id serial primary key, kind text, wkb_geometry bytea);
CREATE TABLE town.hidden (id serial primary key, wkb_geometry bytea);
CREATE TABLE town.plain (id serial primary key, amount int);
COMMENT ON TABLE town.roads IS 'Roads of the town';
INSERT INTO town.roads (name, wkb_geometry)
  SELECT 'r' || i, decode('0102000000020000000000000000000000' || '00000000000000000000000000002440'
    || '0000000000002440', 'hex') FROM generate_series(1, 7) i;
INSERT INTO town.trees (kind, wkb_geometry)
  SELECT 'oak', decode('0101000000000000000000144000000000000014' || '40', 'hex')
  FROM generate_series(1, 30);
CREATE VIEW geometry_columns AS
  SELECT n.nspname::text AS f_table_schema, c.relname::text AS f_table_name,
         'wkb_geometry'::text AS f_geometry_column, 2 AS coord_dimension, 4326 AS srid,
         'GEOMETRY'::text AS type
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'wkb_geometry'
  WHERE c.relkind = 'r';
CREATE VIEW geography_columns AS
  SELECT ''::text AS f_table_schema, ''::text AS f_table_name, ''::text AS f_geography_column,
         2 AS coord_dimension, 0 AS srid, ''::text AS type WHERE false;
CREATE ROLE reader LOGIN PASSWORD 'le"s\\e''n 1';
GRANT USAGE ON SCHEMA town TO reader;
GRANT SELECT ON town.roads, town.trees, town.plain, geometry_columns, geography_columns,
  spatial_ref_sys TO reader;
"""
PASSWORD = "le\"s\\e'n 1"


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[int]:
    work = tmp_path_factory.mktemp("pg")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    programs = Path(PROGRAMS)

    def run(name: str, *arguments: str, text: str | None = None) -> None:
        out = subprocess.DEVNULL
        subprocess.run([programs / f"{name}.exe", *arguments], check=True, input=text, text=True,
                       encoding="utf-8", stdout=out, timeout=60)  # fmt: skip

    data = str(work / "data")
    run("initdb", "-D", data, "-U", "boss", "-A", "scram-sha-256", "-E", "UTF8", "--locale=C",
        f"--pwfile={password_file(work)}")  # fmt: skip
    options = f"-p {port} -c listen_addresses=127.0.0.1"
    run("pg_ctl", "-D", data, "-o", options, "-l", str(work / "log"), "-w", "start")
    os.environ["PGPASSWORD"] = "boss"
    try:
        sql(port, SETUP)
        yield port
    finally:
        run("pg_ctl", "-D", data, "-m", "immediate", "stop")
        del os.environ["PGPASSWORD"]


def password_file(work: Path) -> Path:
    file = work / "password"
    file.write_text("boss")
    return file


def sql(port: int, text: str) -> None:
    command = [str(Path(PROGRAMS) / "psql.exe"), "-h", "127.0.0.1", "-p", str(port), "-U", "boss",
               "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]  # fmt: skip
    subprocess.run(command, input=text, text=True, encoding="utf-8", check=True, timeout=60,
                   stdout=subprocess.DEVNULL)  # fmt: skip


@needs_server
def test_a_database_is_a_source_like_a_folder(server: int, tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, web_dir=tmp_path)
    settings.create_folders()
    body: dict[str, Any] = {"host": "127.0.0.1", "port": server, "database": "postgres",
                            "user": "reader", "password": "wrong"}  # fmt: skip
    address = f"postgresql://reader@127.0.0.1:{server}/postgres"
    with TestClient(create_app(settings), base_url=BASE, client=HOST) as client:
        refused = client.post("/api/sources/database", json=body)
        assert (refused.status_code, refused.json()["detail"]) == (
            400, "The server does not accept this user and password.",
        )  # fmt: skip
        nowhere = client.post("/api/sources/database", json={**body, "database": "x y"})
        assert "does not accept" in nowhere.text  # says nothing about what exists
        assert secrets.load(address) is None
        try:
            added = client.post("/api/sources/database", json={**body, "password": PASSWORD})
            assert added.status_code == 201, added.text
            source = added.json()["id"]
            desk = Scanned(client, tmp_path, wait_until_idle(client, source))
            assert (desk.source["is_database"], desk.source["path"]) == (True, address)
            found = {i["name"]: i for i in desk.search()["items"]}
            # Neither the hidden nor the plain one.
            assert set(found) == {"roads", "trees"}, [
                f["problem"] for f in desk.get("problems")["files"]
            ]
            roads = desk.get(f"datasets/{found['roads']['uid']}")
            assert (roads["kind"], roads["format"], roads["feature_count"]) == (
                "vector", "PostGIS", 7,
            )  # fmt: skip
            assert roads["facts"]["comment"] == "Roads of the town"
            assert roads["full_path"] == f"{address}/town/roads"
            assert roads["preview"] == "ready"
            assert (roads["crs_code"], roads["placement"], roads["bounds"]) == (
                "EPSG:4326", "placed", [0, 0, 10, 10],
            )  # fmt: skip
            page = desk.get(f"datasets/{roads['uid']}/rows", limit=3)
            assert page["total"] == 7
            assert [f["name"] for f in desk.get(f"sources/{source}/folders")] == ["town"]

            # Only what changed is read again, and a new name is no new table.
            client.post("/api/tags/change", json={"what": {"uids": [roads["uid"]]}, "add": ["x"]})
            sql(server, """INSERT INTO town.trees (kind) VALUES ('ash');
                           ALTER TABLE town.roads RENAME TO streets;
                           SELECT pg_stat_force_next_flush();""")  # fmt: skip

            def rescanned() -> bool:
                client.post(f"/api/sources/{source}/scan")
                wait_until_idle(client, source)
                names = {i["name"]: i for i in desk.search()["items"]}
                return "streets" in names and names["trees"]["feature_count"] == 31

            wait_for(rescanned, 40)
            streets = desk.item("streets")
            assert (streets["uid"], streets["tags"]) == (roads["uid"], ["x"])

            # A project names the server, the database and the table.
            with client.app.state.services.catalogue.read() as db:  # type: ignore[attr-defined]
                assert table_in_database(db, "127.0.0.1/postgres", "town.streets") == roads["uid"]
                assert table_in_database(db, "elsewhere/postgres", "town.streets") is None

            # Whoever is not let in sees everything that was known, as offline.
            secrets.save(address, "changed")
            client.post(f"/api/sources/{source}/scan")
            away = wait_until_idle(client, source)
            assert away["online"] is False
            assert {i["name"] for i in desk.search()["items"]} == {"streets", "trees"}
            secrets.save(address, PASSWORD)
            client.post(f"/api/sources/{source}/scan")
            assert wait_until_idle(client, source)["online"] is True

            # The password is nowhere in our files.
            client.post("/api/backups")
            for file in tmp_path.rglob("*"):
                if file.is_file() and file.suffix != ".lock":
                    content = file.read_bytes()
                    assert PASSWORD.encode() not in content, file
            assert client.delete(f"/api/sources/{source}").status_code == 204
            assert secrets.load(address) is None
        finally:
            secrets.forget(address)


@needs_server
def test_the_server_itself_refuses_changes(server: int) -> None:
    from geodacat.extract import postgis
    from geodacat.extract.reader import set_up_gdal

    set_up_gdal()
    root = f"postgresql://reader@127.0.0.1:{server}/postgres"
    ds = postgis.connect(root, PASSWORD)
    with pytest.raises(RuntimeError, match="read-only"):
        ds.ExecuteSQL("CREATE TEMP TABLE x AS SELECT 1; CREATE TABLE town.y (id int)")


def test_passwords_go_together_with_the_catalogue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forgotten: list[str] = []
    monkeypatch.setattr(secrets, "forget", forgotten.append)
    assert main(["forget-passwords", "--data-dir", str(tmp_path)]) == 0  # no catalogue yet
    address = "postgresql://reader@127.0.0.1:5432/rivers"
    catalogue = Catalogue(tmp_path)
    with catalogue.write() as db:
        for path in (address, "D:\\Data"):
            db.execute(
                "INSERT INTO source (uid, path, name, created_at) VALUES (?1, ?1, '', '')", (path,)
            )
    catalogue.close()
    assert main(["forget-passwords", "--data-dir", str(tmp_path)]) == 0
    assert forgotten == [address]
