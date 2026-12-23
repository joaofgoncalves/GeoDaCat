"""A server with an empty catalogue and fresh demo data, for the browser tests.

python scripts/e2e_server.py WORK_FOLDER PORT

It also answers at 127.0.0.2, and takes whoever comes in there for another computer. That address
never leaves this one, so network access can be tried without opening anything to the network.
Nothing here asks the system for rights.
"""

import shutil
import sys
from pathlib import Path
from typing import Any

import demo_clouds
import demo_data
import demo_scenes
import demo_services

from geodacat.api import browse
from geodacat.api.security import Rules
from geodacat.config import Settings, default_web_dir
from geodacat.network import firewall, firewall_linux, neighbours, service, shares_linux
from geodacat.online import directory
from geodacat.serve import serve

GUESTS = "127.0.0.2"


def invent_linux_network(work: Path) -> None:
    """There, folders of others are found once the file manager has connected them."""
    shares = [(str(work / name), f"\\\\STUDIO-NAS\\{name}") for name in ("Archive", "Satellite")]
    shares_linux.connected = lambda: iter(shares)
    neighbours.known = lambda sources: [
        neighbours.Place("Satellite on STUDIO-NAS", str(work / "Satellite"), "drive"),
    ]
    firewall_linux.hint = lambda port, address: firewall_linux.Hint(
        "ufw", f"sudo ufw allow from 127.0.0.0/24 to any port {port} proto tcp"
    )


def invent_network(work: Path) -> None:
    """Computers that exist only here. `STUDIO-NAS` shares the folder with the satellite images."""
    shared = {"Satellite": work / "Satellite", "Archive": work / "Clouds"}
    really = browse.folders_in

    def shares(server: str) -> list[str]:
        if server.upper() == "STUDIO-NAS":
            return sorted(shared)
        raise neighbours.SignIn if server.upper() == "TOWN-SERVER" else neighbours.NoAnswer

    def folders_in(folder: Path) -> list[browse.FolderEntry]:
        server, _, rest = str(folder).removeprefix("\\\\").partition("\\")
        if server.upper() != "STUDIO-NAS":
            return really(folder)
        share, _, inside = rest.partition("\\")
        found = really(shared[share] / inside)
        return [browse.FolderEntry(name=one.name, path=str(folder / one.name)) for one in found]

    neighbours.computers = lambda: ["\\\\STUDIO-NAS", "\\\\TOWN-SERVER"]
    neighbours.shares = shares
    neighbours.known = lambda sources: [
        neighbours.Place("Maps on OFFICE (Z:)", "Z:\\", "drive"),
    ]
    browse.folders_in = folders_in


def invent_directory(url: str) -> None:
    """An office whose services run here, before those of the real directory."""
    office: dict[str, Any] = {
        "area": "Portugal",
        "terms": "CC BY 4.0",
        "use": "free",
        "checked": "2026-12-22",
    }
    offers = [
        directory.Listed("landcover", "Invented maps", {"wms": f"{url}/wms"}, **office),
        directory.Listed("water", "Invented wells",
                         {"wmts": f"{url}/wmts", "wfs": f"{url}/wfs"}, original="Poços", **office),
        directory.Listed("nature", "Invented parks",
                         {"arcgis": f"{url}/arcgis/rest/services/Nature/MapServer"},
                         **{**office, "use": "limited", "terms": "For schools only"}),
        directory.Listed("sea", "Lost service", {"wms": f"{url}/nothing"}, silent=True, **office),
    ]  # fmt: skip
    own = directory.Shelf("office", "Portugal", "Office of Inventions", "Nothing here is real",
                          "Maps and wells.", services=offers)  # fmt: skip
    others = directory.shelves()
    directory.shelves = lambda: (own, *others)  # type: ignore[assignment]


if __name__ == "__main__":
    work, port = Path(sys.argv[1]).resolve(), int(sys.argv[2])
    if work.exists() and not (work / "made-by-e2e").exists():
        raise SystemExit(f"{work} was not made by this script, so it is left alone.")
    shutil.rmtree(work, ignore_errors=True)
    demo_data.build(work / "Câmara")
    demo_scenes.build(work / "Satellite")
    demo_clouds.build(work / "Clouds")
    (work / "made-by-e2e").touch()
    firewall.lets_others_in = lambda port: True
    firewall.public_networks = lambda: ["Café"]
    setattr(service, "own_addresses", lambda: [GUESTS])  # noqa: B010
    (invent_network if sys.platform == "win32" else invent_linux_network)(work)
    rules = Rules(is_host=lambda client, server: server != GUESTS)
    settings = Settings(data_dir=work / "catalogue", web_dir=default_web_dir(), port=port)
    with demo_services.running(port + 10) as web:  # invented web services
        invent_directory(web.url)
        serve(settings, rules=rules)
