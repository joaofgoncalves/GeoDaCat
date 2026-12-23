"""Whose program is behind a connection from this computer.

On Linux several people may work on one computer at the same time, and all of them reach
127.0.0.1. Only the one who runs GeoDaCat may use it there.
"""

import ipaddress
import os
import sys
from pathlib import Path

TABLES = (Path("/proc/net/tcp"), Path("/proc/net/tcp6"))
MAPPED = "0000000000000000FFFF0000"  # how the second table writes an address of four numbers
End = tuple[str, int]  # address and port


def written(end: End) -> str:
    """`0100007F:2221` for 127.0.0.1:8737, as the kernel writes it."""
    number = int.from_bytes(ipaddress.IPv4Address(end[0]).packed, sys.byteorder)
    return f"{number:08X}:{end[1]:04X}"


def user_behind(client: End, server: End) -> int | None:
    """The user whose program has opened a connection. None when nobody holds it any more: a
    program that has closed it is no longer told apart from one of the administrator."""
    pairs = (
        f" {written(client)} {written(server)} ",
        f" {MAPPED}{written(client)} {MAPPED}{written(server)} ",
    )
    for _ in range(3):  # a table that changes while it is read may lack a line
        for table, pair in zip(TABLES, pairs, strict=True):
            try:
                text = table.read_text(encoding="ascii")
            except OSError:
                continue
            at = text.find(pair)
            if at >= 0:
                fields = text[at : text.find("\n", at)].split()
                user, socket = int(fields[6]), int(fields[8])
                return user if socket else None
    return None


def is_own_user(client: End, server: End) -> bool:
    """Also true for the administrator, whom nothing could stop anyway."""
    if sys.platform == "win32":
        return True
    if not TABLES[0].exists():
        return True  # nobody can tell
    try:
        return user_behind(client, server) in (0, os.getuid())
    except ValueError:  # not an address of four numbers
        return False
