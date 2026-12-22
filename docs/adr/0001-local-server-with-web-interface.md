# 1. Local server with a web interface

**Status:** accepted, 2026-12-19. The window is described in [ADR 20](0020-a-window-of-our-own.md) since 1.0.2.

One PC runs a server and keeps the catalogue. Every user, including the one at that PC, uses the same web interface. `GeoDaCat.exe` opens it in an Edge app window.

**Why:** one interface to build, nothing to install on other PCs, and one process that owns the database.

**Rejected:** a native window with Tauri (adds Rust and a second update path for the same result); a Windows service (cannot see mapped drives or use the user's NAS sign-in).
