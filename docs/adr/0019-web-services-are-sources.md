# 19. Web services are sources, and their layers are datasets

**Status:** accepted, 2026-12-22

A service (WMS, WMTS, WFS, OGC API Features, STAC, map tiles) is a row in `source`, as folders and databases are. Its path is the kind and the address, such as `wms:https://example.org/ows`. Its layers take the place of files. Everything that works with datasets works with them.

**Rules**

- **Only the server process goes to the internet,** through `online/fetch.py`. Reader processes keep having none (ADR 16). They get what was fetched as a file and take it apart, because answers of strangers may be damaged or hostile (rule 2 in `AGENTS.md`).
- **Only addresses that the user added are asked.** The interface names a dataset, never an address. Redirects are followed to http and https only, and a password goes to no other host. Only the person at this computer may add or change a service, because its address may lead into their network.
- **The browser asks our server, not the service.** Many services allow no other web pages, some have no https, and some need a password.
- **Passwords and keys** live in the Windows Credential Manager. Keys inside an address (`?token=`) are taken out of it before it is saved.
- **Services are asked politely:** at most four requests at a time for each host, answers are kept for a while, previews are drawn only when somebody looks at them, and a scan reads one document.
- **Nothing is asked before the user does something** that needs it. A layer on the map or a background is remembered, and asked for again when the window opens.
- **Credits** of a layer are shown wherever it is, and printed.
- A service that does not answer is offline, and its layers stay (rule 3).
