-- Troubles that the user has seen and lives with. A file keeps the state and the signature it had
-- then, so the word ends by itself when either of them changes.
ALTER TABLE asset ADD COLUMN dismissed TEXT;
CREATE TABLE dismissed_folder (
  source_id  INTEGER NOT NULL REFERENCES source ON DELETE CASCADE,
  path       TEXT NOT NULL,
  problem    TEXT NOT NULL,  -- another one is reported again
  PRIMARY KEY (source_id, path)
) STRICT, WITHOUT ROWID;
