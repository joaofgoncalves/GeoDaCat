"""Takes away a process's right to change files (ADR 9)."""

import ctypes
import os
import shutil
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path

TOKEN_QUERY, TOKEN_ADJUST_DEFAULT = 0x0008, 0x0080
TOKEN_INTEGRITY_LEVEL = 25
SE_GROUP_INTEGRITY = 0x20
LOW = "S-1-16-4096"
WRITABLE_AT_LOW = "S:(ML;OICI;NW;;;LW)"  # the label, also for everything made inside
SE_FILE_OBJECT, OWNER, LABEL = 1, 0x01, 0x10
TOKEN_USER = 1
# Windows itself, administrators, and what installs parts of Windows.
KEEPERS = (
    "S-1-5-18", "S-1-5-32-544",
    "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464",
)  # fmt: skip
NO_CRASH_WINDOWS = 0x0001 | 0x0002 | 0x8000


def lower_own_rights() -> None:
    """Afterwards Windows refuses writes to normal folders. This cannot be undone."""
    if sys.platform != "win32":
        return
    from ctypes import wintypes

    class SidAndAttributes(ctypes.Structure):
        _fields_ = (("sid", ctypes.c_void_p), ("attributes", wintypes.DWORD))

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
    )  # fmt: skip
    advapi32.ConvertStringSidToSidW.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))
    advapi32.GetLengthSid.argtypes = (ctypes.c_void_p,)
    advapi32.SetTokenInformation.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    )  # fmt: skip
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)

    def check(ok: int) -> None:
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    token, sid = wintypes.HANDLE(), ctypes.c_void_p()
    check(
        advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), TOKEN_QUERY | TOKEN_ADJUST_DEFAULT, ctypes.byref(token)
        )
    )
    try:
        check(advapi32.ConvertStringSidToSidW(LOW, ctypes.byref(sid)))
        label = SidAndAttributes(sid, SE_GROUP_INTEGRITY)
        size = ctypes.sizeof(label) + advapi32.GetLengthSid(sid)
        check(advapi32.SetTokenInformation(token, TOKEN_INTEGRITY_LEVEL, ctypes.byref(label), size))
    finally:
        kernel32.LocalFree(sid)
        kernel32.CloseHandle(token)


def is_ours(path: Path) -> bool:
    """Whether this user, an administrator or Windows has made a file or folder, and no other
    account on this computer."""
    if sys.platform != "win32":
        return True
    try:
        return owner_of(path) in {*KEEPERS, own_account()}
    except OSError:
        return False


def owner_of(path: Path) -> str:
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.GetNamedSecurityInfoW.argtypes = (
        wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    )  # fmt: skip
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    owner, description = ctypes.c_void_p(), ctypes.c_void_p()
    problem = advapi32.GetNamedSecurityInfoW(
        str(path), SE_FILE_OBJECT, OWNER, ctypes.byref(owner), None, None, None,
        ctypes.byref(description),
    )  # fmt: skip
    if problem:
        raise ctypes.WinError(problem)
    try:
        return spelled(owner)
    finally:
        kernel32.LocalFree(description)


@lru_cache(maxsize=1)
def own_account() -> str:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
    )  # fmt: skip
    advapi32.GetTokenInformation.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )  # fmt: skip
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    token, size = wintypes.HANDLE(), wintypes.DWORD()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        room = (ctypes.c_void_p * 64)()  # begins with where the account stands
        if not advapi32.GetTokenInformation(
            token, TOKEN_USER, room, ctypes.sizeof(room), ctypes.byref(size)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return spelled(ctypes.c_void_p(room[0]))
    finally:
        kernel32.CloseHandle(token)


def spelled(account: ctypes.c_void_p) -> str:
    """As S-1-5-18."""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    text = ctypes.c_void_p()
    if not advapi32.ConvertSidToStringSidW(account, ctypes.byref(text)) or not text.value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.wstring_at(text.value)
    finally:
        kernel32.LocalFree(text)


def temporary_folder() -> Path:
    return Path(tempfile.gettempdir()) / "GeoDaCat readers"


def remove_old_folders(home: Path, prefix: str) -> None:
    """Discard folders left behind for more than a day by other reader pools."""
    cutoff = time.time() - 86_400
    for left in home.parent.glob(f"{prefix}*"):
        if left == home:
            continue
        try:
            modified = left.stat().st_mtime
        except FileNotFoundError:
            continue  # another pool closed after the listing
        if modified < cutoff:
            shutil.rmtree(left, ignore_errors=True)


def use_own_temporary_folder() -> None:
    """The only place where a process without rights can write. To be called before losing them.

    Libraries need it: SQLite, for example, sorts long lists in a file, also inside PROJ.
    """
    if sys.platform != "win32":
        return
    folder = make_temporary_folder()
    os.environ["TMP"] = os.environ["TEMP"] = str(folder)
    tempfile.tempdir = None  # a library may have asked for the folder before


def make_temporary_folder() -> Path:
    """It is missing on a new computer, and after somebody has emptied the temporary files."""
    folder = temporary_folder()
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        let_readers_write(folder)
    return folder


def let_readers_write(folder: Path) -> None:
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p,
    )  # fmt: skip
    advapi32.GetSecurityDescriptorSacl.argtypes = (
        ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.BOOL),
    )  # fmt: skip
    advapi32.SetNamedSecurityInfoW.argtypes = (
        wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p,
    )  # fmt: skip
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    description, label = ctypes.c_void_p(), ctypes.c_void_p()
    present, by_default = wintypes.BOOL(), wintypes.BOOL()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        WRITABLE_AT_LOW, 1, ctypes.byref(description), None
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        advapi32.GetSecurityDescriptorSacl(
            description, ctypes.byref(present), ctypes.byref(label), ctypes.byref(by_default)
        )
        problem = advapi32.SetNamedSecurityInfoW(
            str(folder), SE_FILE_OBJECT, LABEL, None, None, None, label
        )
    finally:
        kernel32.LocalFree(description)
    if problem:
        raise ctypes.WinError(problem)


def crash_quietly() -> None:
    """No "program has stopped working" window, which would keep a crashed reader alive."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetErrorMode(NO_CRASH_WINDOWS)
