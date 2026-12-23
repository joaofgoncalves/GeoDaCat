"""A PostGIS database as a source: `postgresql://user@host:5432/name`, without its password.

Its tables take the place of files. Their path is `schema/table`.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Self
from urllib.parse import quote, unquote, urlsplit

from geodacat.errors import Refused
from geodacat.online import address as online
from geodacat.paths import bare, separator_of

PREFIX = "postgresql://"
FORMAT = "PostGIS"


def is_database(path: str | Path) -> bool:
    return str(path).startswith(PREFIX)


def has_files(path: str | Path) -> bool:
    """Whether a source is a folder, and neither a database nor a web service."""
    return not (is_database(path) or online.is_service(path))


@dataclass(frozen=True)
class Address:
    host: str
    port: int
    database: str
    user: str

    @classmethod
    def parse(cls, text: str) -> Self:
        found = urlsplit(text)
        return cls(
            found.hostname or "", found.port or 5432,
            unquote(found.path.strip("/").split("/")[0]), unquote(found.username or ""),
        )  # fmt: skip

    @classmethod
    def checked(cls, host: str, port: int, database: str, user: str) -> Self:
        host, database, user = host.strip().lower(), database.strip(), user.strip()
        if not re.fullmatch(r"[\w.-]+|\[?[0-9a-f:]+\]?", host):
            raise Refused("Please give the name or address of the server, without anything else.")
        if not database or not user:
            raise Refused("Please give the name of the database and of the user.")
        return cls(host.strip("[]"), port, database, user)

    def __str__(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        user, database = quote(self.user, safe=""), quote(self.database, safe="")
        return f"{PREFIX}{user}@{host}:{self.port}/{database}"


def joined(root: str, path: str) -> str:
    """The address of a table or of the layer of a web service, or the path of a file."""
    if online.is_service(root):
        return online.joined(root, path)
    if is_database(root):
        return f"{root}/{path}"
    if os.name != "nt" and separator_of(root) == "\\":  # as other computers know it
        return "\\".join([bare(root), *filter(None, path.split("/"))])
    return str(Path(root) / path)


def split(address: str) -> tuple[str, str, str]:
    """The database, the schema and the table of `postgresql://.../name/schema/table`."""
    root = str(Address.parse(address))
    _, _, inside = address.removeprefix(root).partition("/")
    schema, _, table = inside.partition("/")
    return root, schema, table
