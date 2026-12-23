# 5. No login; network access off by default

**Status:** accepted, 2026-12-19

There are no accounts. The server listens only on this computer until the user switches network access on. Then everyone on the network can do everything, unless "Allow changes only from this computer" is on.

**Why:** the maintainer's choice for homes and small offices.

**Consequence:** `Host` and `Origin` are checked on every request, so a website open in someone's browser cannot drive the app. Every answer forbids to be shown inside another page, where clicks could be steered, and lets no script run that is not ours (`HEADERS` in `api/security.py`). All permission checks go through one function, so accounts can be added later. The details are in [ADR 12](0012-use-from-other-computers.md).
