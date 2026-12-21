# 17. Private fonts for printed maps

**Status** Accepted 2026-12-21 at the maintainer's request. Amends only the font limit in ADR 14.

Keep the five Windows families for old maps. Bundle IBM Plex Sans Condensed, Serif and Mono, including bold and italic faces. Load these fonts privately in the drawing process. The system font collection stays unchanged. Ship the SIL Open Font License with the fonts. Keep the existing fallback for missing glyphs.
