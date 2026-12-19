-- What the scan concludes about a dataset, beyond the facts in the file.
ALTER TABLE dataset ADD COLUMN position TEXT NOT NULL DEFAULT 'none' CHECK (position IN
  ('located',    -- has a place on the map
   'doubtful',   -- coordinates and coordinate system do not fit together
   'missing',    -- should have a place, but does not say where
   'picture',    -- an ordinary image: a plot, a scan, a photo
   'none'));     -- a table or an empty layer
ALTER TABLE dataset ADD COLUMN theme TEXT;
ALTER TABLE dataset ADD COLUMN year INTEGER;
ALTER TABLE dataset ADD COLUMN year_from TEXT CHECK (year_from IN ('name', 'metadata', 'folder'));
ALTER TABLE dataset ADD COLUMN outlined INTEGER NOT NULL DEFAULT 0 CHECK (outlined IN (0, 1));
-- 0 means: build the search text again. Set when something changes that the text contains.
ALTER TABLE dataset ADD COLUMN indexed INTEGER NOT NULL DEFAULT 0 CHECK (indexed IN (0, 1));
CREATE INDEX dataset_to_index ON dataset (id) WHERE indexed = 0;

UPDATE dataset SET position = CASE
  WHEN placement = 'placed' THEN 'located'
  WHEN placement IN ('doubtful', 'implausible') THEN 'doubtful'
  WHEN placement = 'no-crs' AND kind = 'raster' AND crs_wkt IS NULL AND band_count <= 4
    AND json_extract(facts, '$.has_coordinates') = 0
    AND json_extract(facts, '$.bands[0].type') IN ('Byte', 'UInt16') THEN 'picture'
  WHEN placement = 'no-crs' THEN 'missing'
  ELSE 'none' END;

-- Whole words, for short terms such as "s2". Holds no copy of the text.
CREATE VIRTUAL TABLE search_words USING fts5 (
  name, place, fields, about,
  content = '', contentless_delete = 1, prefix = '1 2',
  tokenize = 'unicode61 remove_diacritics 2'
);
-- Any three letters in a row, for parts of words.
CREATE VIRTUAL TABLE search_parts USING fts5 (
  name, place, fields, about,
  content = '', contentless_delete = 1,
  tokenize = 'trigram remove_diacritics 1'
);
CREATE TRIGGER dataset_deleted AFTER DELETE ON dataset BEGIN
  DELETE FROM search_words WHERE rowid = old.id;
  DELETE FROM search_parts WHERE rowid = old.id;
END;

-- Where the corners of the picture lie on Earth: [[lon, lat], ...] clockwise from the top left.
ALTER TABLE preview ADD COLUMN corners TEXT CHECK (json_valid(corners));
-- Drawing now also finds the true outline of the data, so everything is drawn once more.
UPDATE preview SET state = 'waiting', attempts = 0 WHERE state = 'ready';

CREATE INDEX asset_same_content ON asset (fingerprint, id) WHERE fingerprint IS NOT NULL;
DROP INDEX asset_fingerprint;

-- In square degrees, to compare sizes without loading shapes.
ALTER TABLE footprint_part ADD COLUMN area REAL NOT NULL DEFAULT 0;
UPDATE footprint_part SET area = (east - west) * (north - south);

ALTER TABLE dataset ADD COLUMN sort_name TEXT NOT NULL DEFAULT '';

-- Grows with every change that a search could see. The copy in memory is compared with it.
CREATE TABLE revision (number INTEGER NOT NULL) STRICT;
INSERT INTO revision VALUES (1);
CREATE TRIGGER revision_dataset_new AFTER INSERT ON dataset BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_dataset_changed AFTER UPDATE ON dataset BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_dataset_gone AFTER DELETE ON dataset BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_asset AFTER UPDATE OF state, size, modified_at, path, folder_id ON asset BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_source AFTER UPDATE OF online, name ON source BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_footprint AFTER INSERT ON footprint_part BEGIN UPDATE revision SET number = number + 1; END;
