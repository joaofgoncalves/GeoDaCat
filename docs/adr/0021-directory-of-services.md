# 21. A directory of web services, kept by hand

**Status:** accepted, 2026-12-22. Extends [ADR 19](0019-web-services-are-sources.md).

"Add a web service" offers about eleven hundred services of institutions: DGT and Copernicus as completely as we could find them, other institutions chosen. They stand in `server/geodacat/online/directory/`, one file for an institution or a part of it, read by `online/directory.py`.

**Why files of our own:** People new to GIS do not know addresses, and catalogues of countries (SNIG, INSPIRE) list a service many times, with names such as "WMS" or "Untitled". A list written by people can say in plain words what somebody gets, and what the terms are.

**What may stand there**

- It answers without a login, and GeoDaCat itself can read it.
- It has a name that says what is seen, in English, beside the name the institution gives it. No abbreviation without its meaning.
- One dataset is one entry. Pictures (WMS, WMTS, tiles) and shapes (WFS, OGC API) of it are ways of the same entry.
- Its terms are stated: `free` with or without credit, `limited` where they exclude somebody or something, `unstated` where nobody could confirm them. The mark helps to choose. It is no legal advice.
- No working copies, no layers for testing, no plans of single towns, no addresses that an institution does not publish, nothing whose description is above the limit of `fetch.py`.
- An official service that is silent when it is checked may stay, marked `silent`.

**Rules**

- **Opening the window asks nobody.** Services are asked when somebody has chosen them, never before (ADR 19).
- **Adding a service** is one entry in a file. `pixi run pytest server/tests/online/test_directory.py` finds what is missing or stands there twice.
- **Before a release** `pixi run python scripts/check_services.py` asks every service, with GeoDaCat's own code, and says which entries need care. It needs the internet, so it is not part of the checks. Change the date `checked` of a file after that.
- **A service that somebody has added stays in their catalogue** when it leaves the directory.

**Rejected**

- Reading the list from the internet: a new door to the outside, an owner for the server behind it, and no list without a connection.
- Asking catalogues such as SNIG when somebody searches: good for experts, but it brings back the names and the doubles. It could be added beside the directory later.
