"""One rule in Windows Firewall: this program, this port, private networks, same subnet.

Reading rules needs no rights. Changing them needs an administrator, so Windows asks the user
each time. GeoDaCat never has those rights itself.
"""

import ctypes
import json
import logging
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

RULE = "GeoDaCat"
POLICY = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
CANCELLED = 1223
PATIENCE = 180_000  # milliseconds the user may look at the question of Windows


class NotAllowed(Exception):
    """The rule was not made. The message is fit to show to the user."""


@dataclass(frozen=True)
class Rule:
    allows: bool
    active: bool
    incoming: bool
    program: str
    port: str
    profiles: frozenset[str]  # empty means all


def parse(text: str) -> Rule:
    """`v2.32|Action=Allow|Active=TRUE|Dir=In|Protocol=6|Profile=Private|LPort=8737|App=...|`"""
    pairs = [part.split("=", 1) for part in text.split("|") if "=" in part]
    facts = dict(pairs)
    return Rule(
        allows=facts.get("Action") == "Allow",
        active=facts.get("Active", "").upper() == "TRUE",
        incoming=facts.get("Dir") == "In",
        program=facts.get("App", ""),
        port=facts.get("LPort", ""),
        profiles=frozenset(value for name, value in pairs if name == "Profile"),
    )


def is_open(rules: list[Rule], program: str, port: int) -> bool:
    """Whether others get through. A rule that blocks wins over one that allows."""
    ours = [
        rule
        for rule in rules
        if rule.active and rule.incoming and rule.program.lower() == program.lower()
        and rule.port in ("", str(port)) and (not rule.profiles or "Private" in rule.profiles)
    ]  # fmt: skip
    return any(rule.allows for rule in ours) and all(rule.allows for rule in ours)


def lets_others_in(port: int) -> bool:
    return not is_switched_on() or is_open(read_rules(), sys.executable, port)


def read_rules() -> list[Rule]:
    if sys.platform != "win32":
        return []
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{POLICY}\FirewallRules") as key:
        values = [winreg.EnumValue(key, i)[1] for i in range(winreg.QueryInfoKey(key)[1])]
    return [parse(value) for value in values if isinstance(value, str)]


def is_switched_on() -> bool:
    """For private networks. Other security programs may replace it."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{POLICY}\StandardProfile") as key:
            return bool(winreg.QueryValueEx(key, "EnableFirewall")[0])
    except OSError:
        return True


def commands(program: str, port: int, system: str) -> str:
    """What the administrator's command line gets. Rules Windows made for this program go first,
    because it blocks a program whose first question was answered with Cancel."""
    if any(char in program for char in '"%\r\n'):
        raise NotAllowed(f"Windows Firewall cannot take a rule for {program}.")
    netsh = f'"{system}\\netsh.exe" advfirewall firewall'
    return (
        f'{netsh} delete rule name=all dir=in program="{program}" & '
        f'{netsh} add rule name="{RULE}" dir=in action=allow protocol=TCP localport={int(port)} '
        f'profile=private remoteip=localsubnet program="{program}" enable=yes '
        'description="Lets computers on your private network use the GeoDaCat catalogue."'
    )


def allow(port: int) -> None:
    """Has Windows ask for an administrator and adds the rule. Waits for the answer."""
    if sys.platform != "win32":
        raise NotAllowed("This works on Windows only.")
    system = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(system, 260)
    command = commands(sys.executable, port, system.value)
    run_as_administrator(f"{system.value}\\cmd.exe", f'/d /s /c "{command}"')
    if not lets_others_in(port):
        raise NotAllowed("Windows Firewall did not take the rule for GeoDaCat.")


def run_as_administrator(program: str, arguments: str) -> None:
    if sys.platform != "win32":
        raise NotAllowed("This works on Windows only.")
    from ctypes import wintypes

    class Request(ctypes.Structure):
        _fields_ = (
            ("size", wintypes.DWORD), ("mask", wintypes.ULONG), ("window", wintypes.HWND),
            ("verb", wintypes.LPCWSTR), ("file", wintypes.LPCWSTR),
            ("parameters", wintypes.LPCWSTR), ("directory", wintypes.LPCWSTR),
            ("show", ctypes.c_int), ("instance", wintypes.HINSTANCE), ("ids", ctypes.c_void_p),
            ("class_name", wintypes.LPCWSTR), ("class_key", wintypes.HKEY),
            ("hot_key", wintypes.DWORD), ("icon", wintypes.HANDLE), ("process", wintypes.HANDLE),
        )  # fmt: skip

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    keep_handle, no_message = 0x40, 0x400
    # With the user's window as its owner, the question comes to the front and not only to the
    # taskbar. The shell also expects that its thread has been prepared.
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    window = ctypes.WinDLL("user32").GetForegroundWindow()
    request = Request(
        size=ctypes.sizeof(Request), mask=keep_handle | no_message, window=window, verb="runas",
        file=program,
        parameters=arguments, show=0,
    )  # fmt: skip
    if not shell32.ShellExecuteExW(ctypes.byref(request)):
        error = ctypes.get_last_error()
        ctypes.windll.ole32.CoUninitialize()
        if error == CANCELLED:
            raise NotAllowed("Windows was not allowed to change its firewall.")
        raise NotAllowed(f"Windows could not change its firewall: {ctypes.FormatError(error)}")
    try:
        kernel32.WaitForSingleObject(request.process, PATIENCE)
    finally:
        kernel32.CloseHandle(request.process)
        ctypes.windll.ole32.CoUninitialize()


def public_networks() -> list[str]:
    """Connected networks that Windows treats as public. Our rule does not apply there."""
    if sys.platform != "win32":
        return []
    ask = "Get-NetConnectionProfile | Select-Object Name, NetworkCategory | ConvertTo-Json"
    utf8 = "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
    try:
        done = subprocess.run(
            ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", utf8 + ask),
            capture_output=True, timeout=20, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW, cwd=Path(sys.executable).parent,
        )  # fmt: skip
        found: Any = json.loads(done.stdout.decode("utf-8-sig") or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        log.exception("Asking for the kind of network failed")
        return []
    networks = found if isinstance(found, list) else [found]
    return [str(n["Name"]) for n in networks if n["NetworkCategory"] in (0, "Public")]
