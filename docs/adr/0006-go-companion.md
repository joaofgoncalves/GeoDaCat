# 6. One small Go program for tray, launcher and links

**Status:** accepted, 2026-12-19

`GeoDaCat.exe` shows the tray icon, starts and restarts the server, opens the window, and will handle `geodacat://` links. The client for other PCs is the same program without the server.

**Why:** client PCs need a small program without Python, and the host needs a launcher with its own name and icon. One program does both.

**Consequence:** links carry only a dataset ID. The program asks its own configured host for the path, so a website cannot send a PC to a hostile network share.
