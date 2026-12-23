# 17. Private fonts for printed maps

**Status** Accepted 2026-12-21 at the maintainer's request. Amends only the font limit in ADR 14. Extended 2026-12-23 for Linux.

Keep the five Windows families for old maps. Bundle IBM Plex Sans Condensed, Serif and Mono, including bold and italic faces. Load these fonts privately in the drawing process. The system font collection stays unchanged. Ship the SIL Open Font License with the fonts. Keep the existing fallback for missing glyphs.

**On Linux** the five Windows families are missing. Free ones stand in for them, which were made with the same widths, so that lines break at the same places. They lie in `composer/fonts/standins` and only in the packages for Linux:

| A map asks for | It gets | Widths |
|---|---|---|
| Segoe UI | Selawik. Italic is the upright one, made to lean | the same; italic up to 2 % wider |
| Arial | Liberation Sans | the same |
| Times New Roman | Liberation Serif | the same |
| Calibri | Carlito | the same |
| Georgia | Gelasio | the same |

All are under the SIL Open Font License. Letters that they lack (Greek and Cyrillic in Selawik and Gelasio, signs such as ′) come from Liberation, other scripts from the fonts of the system, which `geodacat/fonts.py` finds through fontconfig. Names in the document stay those of Windows, so one map works on both systems. `test_draw.py` holds the widths measured on Windows.
