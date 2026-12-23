# 23. GeoDaCat on Linux

**Status:** accepted, 2026-12-23, at the maintainer's request

GeoDaCat runs on Linux with the same server and the same interface as on Windows. What the systems do differently lies in files of their own, so that neither gets in the way of the other.

| Question | Decision | Why |
|---|---|---|
| Processors and age | Intel/AMD and ARM, 64-bit, glibc 2.28 or newer (about 2020 on) | What conda-forge builds for. Alpine and others without glibc are left out |
| Packages | `.deb` and `.rpm` in `/opt/geodacat`, and an AppImage that needs no rights | Together they reach nearly every system. Flatpak and Snap shut a program in, and GeoDaCat has to read any folder |
| Window | The browser of the user: Chrome, Chromium, Edge or Brave as a window without tabs, else a tab of the default browser | A window of our own (ADR 20) needs a library that differs from system to system and would have to be built for each |
| Icon near the clock | Where the desktop has a place for it. **Quit GeoDaCat** is also in the menu of the page and on the icon of the program | Plain GNOME shows no such icons |
| Never writing into crawled folders | Landlock: the kernel lets a reader write only into its own temporary folder, on network drives too | Better than on Windows (ADR 9), where network drives are left to our own care. Kernels without it (before 5.13) leave all of it to our care, and the settings say so |
| Who is the host | Whoever connects to `127.0.0.1` must be the user that runs GeoDaCat, or root | Several people share one Linux computer more often than one Windows computer. The kernel says whose connection it is |
| Passwords | The keyring of the desktop (Secret Service), else a file that only the user can read | Servers have no keyring. The interface says where a password goes before it is typed |
| Letters | A path is compared letter by letter, also when the names differ only in upper and lower case | `a.tif` and `A.tif` are two files there |
| Network drives | A drive that is not connected is an empty folder to Linux. A source remembers the drive it was on, and is offline without it | Its entries would be called missing otherwise |
| Firewall | Never changed. The settings show the command for ufw and firewalld | There is no way to ask for an administrator that works everywhere |
| Fonts of maps | Free ones with the same widths ([ADR 17](0017-map-fonts.md)) | A map looks nearly the same on both systems, and lines break at the same places |

**Rules**

- A module that only one system has ends in `_windows` or `_linux` and is imported behind `sys.platform`. The checks look at the types for both systems, wherever they run; the same holds for the Go parts.
- What the interface calls differently lies in `systems` in `en.ts`.
- Nothing asks a drive of the network from the server process without a time limit (`paths.answers`): on Linux, a dead one can hold a program for ever.
- Whatever we start gets the environment of the user, not ours (`desktop_linux.environment`): our libraries would break the file manager.

**Limits:** no ECW and MrSID, which come from QGIS on Windows. No search for other computers; shares that the file manager has connected are listed. No client for other computers: whoever wants to open folders from there installs GeoDaCat.
