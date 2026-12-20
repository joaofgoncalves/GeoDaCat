"""Passwords of databases, kept by Windows and never in the catalogue.

The Credential Manager encrypts them for the signed-in user. A backup of the catalogue holds none.
"""

import ctypes
import sys
from ctypes import wintypes

GENERIC, LOCAL_MACHINE, NOT_FOUND = 1, 2, 1168


class Credential(ctypes.Structure):
    _fields_ = (
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.c_void_p),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    )  # fmt: skip


def target(address: str) -> str:
    return f"GeoDaCat:{address}"


def save(address: str, password: str) -> None:
    if sys.platform != "win32":
        raise OSError("Passwords can only be kept on Windows.")
    secret = password.encode("utf-8")
    blob = ctypes.create_string_buffer(secret, len(secret) or 1)
    entry = Credential(
        Type=GENERIC, TargetName=target(address), CredentialBlobSize=len(secret),
        CredentialBlob=ctypes.cast(blob, ctypes.c_void_p), Persist=LOCAL_MACHINE,
        UserName="GeoDaCat",
    )  # fmt: skip
    library = ctypes.WinDLL("advapi32", use_last_error=True)
    if not library.CredWriteW(ctypes.byref(entry), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def load(address: str) -> str | None:
    if sys.platform != "win32":
        return None
    library = ctypes.WinDLL("advapi32", use_last_error=True)
    found = ctypes.POINTER(Credential)()
    if not library.CredReadW(target(address), GENERIC, 0, ctypes.byref(found)):
        return None
    try:
        size = found.contents.CredentialBlobSize
        return ctypes.string_at(found.contents.CredentialBlob, size).decode("utf-8")
    finally:
        library.CredFree(found)


def forget(address: str) -> None:
    if sys.platform == "win32":
        library = ctypes.WinDLL("advapi32", use_last_error=True)
        library.CredDeleteW(target(address), GENERIC, 0)
