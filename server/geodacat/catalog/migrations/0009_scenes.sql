-- When and by what a dataset was recorded. Filled by the index, from the facts and the name.
ALTER TABLE dataset ADD COLUMN acquired TEXT;        -- ISO, a date or a moment in UTC
ALTER TABLE dataset ADD COLUMN acquired_from TEXT CHECK (acquired_from IN ('metadata', 'name'));
ALTER TABLE dataset ADD COLUMN mission TEXT;
ALTER TABLE dataset ADD COLUMN level TEXT;
ALTER TABLE dataset ADD COLUMN tile TEXT;
ALTER TABLE dataset ADD COLUMN cloud REAL;           -- per cent
ALTER TABLE dataset ADD COLUMN scene TEXT CHECK (scene IS NULL OR json_valid(scene));
-- What deserves a look, as a sum of the numbers in catalog/hints.py.
ALTER TABLE dataset ADD COLUMN hints INTEGER NOT NULL DEFAULT 0;
