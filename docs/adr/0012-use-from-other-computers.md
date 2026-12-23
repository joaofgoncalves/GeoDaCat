# 12. How other computers get in, and what they may do

**Status:** accepted, 2026-12-20. Builds on ADR 5 (no login; network access off by default).

**Listening.** The server for this computer stays on `127.0.0.1`. Network access adds a second listener in the same process, on the same port number, bound to each private IPv4 address separately. It follows when the addresses change. GeoDaCat never listens on an address outside the private ranges.

**Firewall.** One rule in Windows Firewall lets in this program, this port, on private networks, from the same subnet. Windows asks an administrator for it. It stays when network access is switched off or GeoDaCat is removed, because taking it away needs an administrator too; the guide says how. GeoDaCat never holds those rights: it starts `netsh` through the question of Windows and waits. This happens before listening starts, because otherwise Windows asks a question of its own, and Cancel there leaves a rule that blocks GeoDaCat.

**Who is asking.** A request comes from the host when its sender has a loopback address or the same address it connects to. `api/security.py` decides this for every request, in one place. Three levels:

| What | Host | Others | Others, with "Allow changes only from this computer" |
|---|---|---|---|
| Search, look, export | yes | yes | yes |
| Change the catalogue, look through folders of the host | yes | yes | no |
| Network settings, Explorer on the host | yes | no | no |

New API functions that are not `GET` are refused to others by default when changes are limited. A test goes through all of them.

**Names.** On the network, only requests for our own computer name and addresses are answered. This stops websites that point a name of theirs at our address.

**Servers others can send us to.** Windows signs in to every server it is sent to. Another computer may therefore add, look through or name only network paths on the private network. Looking through a folder is a `POST`, although it changes nothing: pictures and links in a page are `GET` and do not say where they come from, so any page could have had a folder on a stranger's server opened. The address of a name is asked for again after a minute, because its owner can change it.

**Opening folders elsewhere.** A web page cannot open Explorer. GeoDaCat Client handles links such as `geodacat://open/COMPUTER:8737/ID`. Any website can call such a link, so:

- it holds no path, only the computer and the id of an entry;
- the client asks the user before it trusts a computer for the first time, and only talks to addresses on the private network, without redirects;
- the path must be a network path to a server on the private network;
- Explorer gets it only to select it. When Explorer is given a program to open, it runs it.

The main installer carries the client's setup program, and the catalogue offers it for download.

**What remains.** Without a login, everybody on the network can see everything, and the connection is not encrypted. The dialog says so. This is for homes and small offices, not for networks with strangers.
