"""What this computer is called and where others can reach it."""

import ipaddress
import socket
import sys
import time
from contextlib import suppress
from functools import lru_cache

# The address ranges of home and office networks. Deliberately without others that Python
# calls private, such as those for documentation.
REMEMBERED = 60  # seconds for which the address of a name holds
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


def is_near(address: str) -> bool:
    """This computer or one around it, in any way of writing its address."""
    try:
        ip = ipaddress.ip_address(address.partition("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_unspecified or ip.is_link_local or is_private(str(ip))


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
        if sys.platform == "win32":
            every = set(socket.gethostbyname_ex(socket.gethostname())[2])
        else:
            from geodacat.network.interfaces_linux import addresses

            every = addresses()
    except OSError:
        every = set()
    found = set(filter(is_private, every))
    first = main_address()
    return sorted(found, key=lambda a: (a != first, ipaddress.ip_address(a)))


def main_address() -> str | None:
    """Asks the system which way it would send something. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return str(probe.getsockname()[0])
        except OSError:
            return None


def is_on_private_network(host: str) -> bool:
    """Whether a computer name leads to this network and not to the internet."""
    found = addresses_of(host, int(time.monotonic() / REMEMBERED))
    return bool(found) and all(is_private(a) or is_loopback(a) for a in found)


def leads_nearby(host: str) -> bool:
    found = addresses_of(host, int(time.monotonic() / REMEMBERED))
    return bool(found) and all(map(is_near, found))


@lru_cache(maxsize=256)
def addresses_of(host: str, _: int) -> frozenset[str]:
    """For a minute only: whoever owns a name can let it lead somewhere else."""
    if not host:  # Windows would name the addresses of this computer
        return frozenset()
    try:
        return frozenset(
            str(info[4][0]).partition("%")[0] for info in socket.getaddrinfo(host, None)
        )
    except (OSError, UnicodeError):
        return frozenset()
