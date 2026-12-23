"""The network connections of this computer. Its own name often leads to 127.0.1.1 only."""

import socket
import struct
import sys
from pathlib import Path

assert sys.platform == "linux"

import fcntl  # noqa: E402

GET_FLAGS, GET_ADDRESS = 0x8913, 0x8915
UP = 1
DEVICES = Path("/sys/class/net")
# Networks between this computer and its own virtual machines.
VIRTUAL = ("vboxnet", "vmnet", "virbr", "docker", "podman", "lxcbr", "lxdbr", "incusbr", "cni")


def addresses() -> set[str]:
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        for _, name in socket.if_nameindex():
            request = struct.pack("256s", name.encode()[:15])
            try:
                answer = fcntl.ioctl(asker, GET_FLAGS, request)
                if not struct.unpack_from("H", answer, 16)[0] & UP or leads_inside(name):
                    continue
                answer = fcntl.ioctl(asker, GET_ADDRESS, request)
            except OSError:
                continue  # it has no address
            found.add(socket.inet_ntoa(answer[20:24]))
    return found


def leads_inside(name: str) -> bool:
    """Whether only programs and virtual machines of this computer are behind it."""
    if name.startswith(VIRTUAL):
        return True
    if not (DEVICES / name / "bridge").is_dir():
        return False
    members = (DEVICES / name / "brif").glob("*")
    return not any((DEVICES / member.name / "device").exists() for member in members)
