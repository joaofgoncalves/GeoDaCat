"""What this computer is called and where others can reach it."""

import ipaddress
import socket
from contextlib import suppress
from functools import lru_cache

# The address ranges of home and office networks. Deliberately without others that Python
# calls private, such as those for documentation.
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def is_private(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6:
        return ip.is_link_local or (ip.is_private and not ip.is_loopback)
    return any(ip in network for network in PRIVATE)


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def computer_name() -> str:
    return socket.gethostname()


def own_names() -> frozenset[str]:
    """Names under which other computers may ask for this one."""
    name = computer_name().lower()
    names = {name, f"{name}.local"}
    with suppress(OSError):
        names.add(socket.getfqdn().lower())
    return frozenset(names)


def own_addresses() -> list[str]:
    """IPv4 addresses on private networks, the one in use for most connections first."""
    try:
        found = {a for a in socket.gethostbyname_ex(socket.gethostname())[2] if is_private(a)}
    except OSError:
        found = set()
    first = main_address()
    return sorted(found, key=lambda a: (a != first, ipaddress.ip_address(a)))


def main_address() -> str | None:
    """Asks Windows which way it would send something. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return str(probe.getsockname()[0])
        except OSError:
            return None


@lru_cache(maxsize=256)
def is_on_private_network(host: str) -> bool:
    """Whether a computer name leads to this network and not to the internet."""
    try:
        found = {str(info[4][0]).split("%")[0] for info in socket.getaddrinfo(host, None)}
    except (OSError, UnicodeError):
        return False
    return bool(found) and all(is_private(a) or is_loopback(a) for a in found)
