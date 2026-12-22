"""A server with an empty catalogue and fresh demo data, for the browser tests.

python scripts/e2e_server.py WORK_FOLDER PORT

It also answers at 127.0.0.2, and takes whoever comes in there for another computer. That address
never leaves this one, so network access can be tried without opening anything to the network.
Nothing here asks Windows for rights.
"""

import shutil
import sys
from pathlib import Path

import demo_clouds
import demo_data
import demo_scenes
import demo_services

from geodacat.api.security import Rules
from geodacat.config import Settings, default_web_dir
from geodacat.network import firewall, service
from geodacat.serve import serve

GUESTS = "127.0.0.2"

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
    rules = Rules(is_host=lambda client, server: server != GUESTS)
    settings = Settings(data_dir=work / "catalogue", web_dir=default_web_dir(), port=port)
    with demo_services.running(port + 10):  # invented web services
        serve(settings, rules=rules)
