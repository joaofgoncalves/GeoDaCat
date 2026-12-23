"""Whether a firewall keeps other computers out, and the command that lets them in.

GeoDaCat never changes it: that needs an administrator, and Linux has no way to ask for one that
works everywhere. Even reading the rules is often not allowed, so this is a hint, not a fact.
"""

import ipaddress
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

UFW = Path("/etc/ufw/ufw.conf")
FIREWALLD = Path("/run/firewalld.pid"), Path("/run/firewalld/firewalld.pid")
PATIENCE = 5.0


@dataclass(frozen=True)
class Hint:
    name: str
    command: str


def hint(port: int, address: str | None) -> Hint | None:
    """None when there is no firewall that we know, or when it lets others in."""
    if ufw_is_on():
        around = f"from {neighbourhood(address)} " if address else ""
        return Hint("ufw", f"sudo ufw allow {around}to any port {port} proto tcp")
    if any(file.exists() for file in FIREWALLD) and not firewalld_allows(port):
        return Hint(
            "firewalld",
            f"sudo firewall-cmd --permanent --add-port={port}/tcp && sudo firewall-cmd --reload",
        )
    return None


def ufw_is_on() -> bool:
    try:
        return bool(re.search(r"^\s*ENABLED=yes\s*$", UFW.read_text(), re.M | re.I))
    except OSError:
        return False


def firewalld_allows(port: int) -> bool:
    program = shutil.which("firewall-cmd")
    if program is None:
        return False
    try:
        done = subprocess.run(
            [program, f"--query-port={port}/tcp"], capture_output=True, timeout=PATIENCE,
            stdin=subprocess.DEVNULL, check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def neighbourhood(address: str) -> str:
    """The usual size of a home or office network."""
    return str(ipaddress.ip_network(f"{address}/24", strict=False))
