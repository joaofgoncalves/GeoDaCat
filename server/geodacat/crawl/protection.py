"""Takes away a process's right to change files (ADR 9)."""

import ctypes
import sys

TOKEN_QUERY, TOKEN_ADJUST_DEFAULT = 0x0008, 0x0080
TOKEN_INTEGRITY_LEVEL = 25
SE_GROUP_INTEGRITY = 0x20
LOW = "S-1-16-4096"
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


def crash_quietly() -> None:
    """No "program has stopped working" window, which would keep a crashed reader alive."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetErrorMode(NO_CRASH_WINDOWS)
