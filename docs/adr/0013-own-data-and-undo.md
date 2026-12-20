# 13. What users add is kept apart, and can be undone

**Status:** accepted, 2026-12-20

Tags, projects, edits and saved searches have tables of their own. Rows point to datasets by id. Scanned tables hold no user data, and the crawler never writes to the tables of users.

Changes of those tables are recorded by database triggers while a *batch* is open (`organise/changes.py`): for every row, what it looked like before. Undoing a batch puts those rows back, in one transaction.

**Why triggers:** every way a row can change is covered, also deletions that follow from other deletions. Code that forgets to record cannot exist. Outside a batch they do nothing.

**Rules**

- A batch cannot be undone while a later one that touched the same rows still stands. The answer names the later one.
- Rows of datasets that have left the catalogue are dropped from the record, so their ids cannot bring tags to other datasets.
- The last 100 batches are kept.
- Repairs change scanned tables, which have no triggers. They write their own record into the same tables and are undone by `repair/apply.py`: the old entry goes back to its place, and an entry that it replaced comes back with its id, tags and projects and is read again.

**Rejected:** SQLite's session extension (not part of Python's module); a copy of the catalogue before each change (too slow with 100,000 datasets, and it would also take back what a scan has found since).
