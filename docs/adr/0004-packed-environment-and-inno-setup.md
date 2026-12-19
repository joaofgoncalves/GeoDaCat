# 4. Packed environment in an Inno Setup installer

**Status:** accepted, 2026-12-19

The installer copies a ready-made Python environment, the server, the web interface and `GeoDaCat.exe`. It installs per user, without administrator rights.

**Why:** builds the same way on a PC and in CI, and avoids single-file packers such as PyInstaller, which antivirus programs often flag.

**Consequence:** nothing in the environment may depend on its original path. `packaging/test-installer.ps1` checks this by installing into a folder with spaces and accents.
