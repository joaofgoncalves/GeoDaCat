"""Passwords of databases and services, kept by the system and never in the catalogue.

A backup of the catalogue holds none.
"""

import sys

if sys.platform == "win32":
    from geodacat import secrets_windows as kept
else:
    from geodacat import secrets_linux as kept


def save(address: str, password: str) -> None:
    kept.save(address, password)


def load(address: str) -> str | None:
    return kept.load(address)


def forget(address: str) -> None:
    kept.forget(address)


def keeper() -> str:
    """Who keeps them: `windows`, `keyring`, or `file` where Linux has no keyring."""
    return kept.keeper()
