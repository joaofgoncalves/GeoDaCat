# 9. Reader processes cannot write to the user's folders

**Status:** accepted, 2026-12-19

A reader process lowers its own Windows integrity level to "low" before it opens any data. Windows then refuses every attempt to create, change or delete files in normal folders, whatever GDAL or another library tries. Readers return their results only through their output pipe.

**Why:** "never write inside a crawled folder" is the promise users rely on most, and format libraries have many ways to break it (`.aux.xml`, `.gfs`, `-wal`, `.qix`).

**Limits**

- **Local drives only.** In a test over a Windows share (`\\localhost\C$`), a process at "low" was refused even reading. A file server does not know the level anyway. So sources on the network get readers without this protection (`--network`), and there only our own care prevents writing. The tests compare the folder before and after reading in both ways.
- On Linux the kernel does this with Landlock, on network drives too ([ADR 23](0023-linux.md)).
- Readers can write in one place only: the folder `GeoDaCat readers` among the temporary files, which carries a "low" label. Libraries need it. PROJ, for example, could not search for a coordinate system with an unknown name without it, because its database sorts long lists in a file.
