"""Asks Windows about a drive. Needs no special rights and opens nothing on it."""

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

assert sys.platform == "win32"

REMOVABLE, FIXED = 2, 3
QUERY = 0x002D1400  # IOCTL_STORAGE_QUERY_PROPERTY
ON_A_CABLE = (4, 7, 12, 13)  # FireWire, USB, SD and MMC cards
SHARE_ALL, OPEN_EXISTING = 0x7, 3


def about(folder: str) -> tuple[str, bool]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    found = ctypes.create_unicode_buffer(32_768)
    # A drive may also be shown as a folder of another one, so its letter alone does not tell.
    if not kernel32.GetVolumePathNameW(os.path.realpath(folder), found, len(found)):
        return "", False
    root = found.value
    kind = ctypes.create_unicode_buffer(64)
    kernel32.GetVolumeInformationW(root, None, 0, None, None, None, kind, len(kind))
    drive_type = kernel32.GetDriveTypeW(root)
    can_leave = drive_type == REMOVABLE or (drive_type == FIXED and bus_of(root) in ON_A_CABLE)
    return kind.value, can_leave


def bus_of(root: str) -> int:
    """How the disk is connected. Windows calls a USB disk "fixed" like the one inside."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
        wintypes.DWORD, wintypes.HANDLE,
    )  # fmt: skip
    kernel32.DeviceIoControl.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
    )  # fmt: skip
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    name = ctypes.create_unicode_buffer(64)
    if not kernel32.GetVolumeNameForVolumeMountPointW(root, name, len(name)):
        return 0
    # No right is asked for, neither to read nor to write. That is enough for this question.
    drive = kernel32.CreateFileW(
        name.value.rstrip("\\"), 0, SHARE_ALL, None, OPEN_EXISTING, 0, None
    )
    if drive in (None, wintypes.HANDLE(-1).value):
        return 0
    try:
        question = (wintypes.DWORD * 3)()  # the properties of the device, in the usual form
        answer = (wintypes.DWORD * 256)()
        size = wintypes.DWORD()
        if not kernel32.DeviceIoControl(
            drive, QUERY, question, ctypes.sizeof(question), answer, ctypes.sizeof(answer),
            ctypes.byref(size), None,
        ):  # fmt: skip
            return 0
        return int(answer[7])  # STORAGE_DEVICE_DESCRIPTOR.BusType
    finally:
        kernel32.CloseHandle(drive)


def synced_by(place: str, nearest: str) -> str | None:
    """OneDrive says where it is, and Windows knows the folders of programs that use its own way
    of showing files in a cloud."""
    from geodacat.paths import is_inside

    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        root = os.environ.get(variable)
        if root and Path(root).is_absolute() and is_inside(place, os.path.realpath(root)):
            return "OneDrive"
    try:
        ask = ctypes.WinDLL("cldapi").CfGetSyncRootInfoByPath
    except (OSError, AttributeError):  # Windows before 2017, and Windows Server
        return None
    ask.argtypes = (
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )  # fmt: skip
    ask.restype = ctypes.c_long
    known, size = ctypes.create_string_buffer(64), wintypes.DWORD()
    is_known = ask(nearest, 0, known, len(known), ctypes.byref(size)) == 0
    return "a cloud program" if is_known else None
