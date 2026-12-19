# 11. An entry follows a file only when its old place is empty

**Status:** accepted, 2026-12-19

Files that are moved or renamed must keep their entry, because ids, tags and projects hang on it. Equal content alone does not prove a move: backups, templates and working copies are equal too. A first version compared dates and gave the entry of a deleted file to its copy.

**Decision**

- Candidates are found by signature (names, sizes and dates of all parts, known from the listing) or, for renamed files, by fingerprint (size and a hash of both ends, known after reading).
- A candidate counts only if its old place can be looked at and the file is not there, or if it was already missing when its drive was last seen. A source that cannot be reached, or that looks empty, has lost nothing.
- If several entries fit, the one whose path ends most like the new one is taken. If two fit equally, none is, and the file is new.
- The fingerprint covers the attribute file of Shapefile, MapInfo TAB and MIF. Layers with equal shapes but other attributes are other data.

**Consequences:** it makes no difference which of two sources is scanned first. Ambiguous cases leave a missing and a new entry, which the repair tools of M6 will connect by hand.
