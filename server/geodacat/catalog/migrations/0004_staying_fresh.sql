-- When to look for changes: {"every": "manual"}, "start", "hours", "day" or "week".
ALTER TABLE source ADD COLUMN schedule TEXT NOT NULL DEFAULT '{"every": "manual"}'
  CHECK (json_valid(schedule));
-- List the files but open none, for drives that would download each file.
ALTER TABLE source ADD COLUMN list_only INTEGER NOT NULL DEFAULT 0 CHECK (list_only IN (0, 1));
-- So many files were gone at once that the user has to confirm it. Nothing is marked until then.
ALTER TABLE source ADD COLUMN held INTEGER NOT NULL DEFAULT 0;

ALTER TABLE asset ADD COLUMN missing_since TEXT;
UPDATE asset SET missing_since = strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now') WHERE state = 'missing';
CREATE INDEX asset_signature ON asset (signature);
