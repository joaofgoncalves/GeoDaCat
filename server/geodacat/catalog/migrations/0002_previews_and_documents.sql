ALTER TABLE source ADD COLUMN paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0, 1));

-- One row per dataset that can have a picture. The picture itself is a file, named by the
-- dataset's uid, and can be made again at any time.
CREATE TABLE preview (
  dataset_id  INTEGER PRIMARY KEY REFERENCES dataset ON DELETE CASCADE,
  state       TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'ready', 'failed')),
  running     INTEGER NOT NULL DEFAULT 0 CHECK (running IN (0, 1)),
  priority    INTEGER NOT NULL DEFAULT 0,
  attempts    INTEGER NOT NULL DEFAULT 0,
  made_at     TEXT,
  partial     INTEGER NOT NULL DEFAULT 0 CHECK (partial IN (0, 1)),  -- shows only a part
  problem     TEXT
) STRICT;
CREATE INDEX preview_next ON preview (priority DESC, dataset_id)
  WHERE state = 'waiting' AND running = 0;

INSERT INTO preview (dataset_id)
  SELECT id FROM dataset WHERE kind <> 'table' AND placement <> 'empty';

-- Metadata files that lie beside the data (ISO 19115, FGDC, Esri, QGIS).
CREATE TABLE document (
  id        INTEGER PRIMARY KEY,
  asset_id  INTEGER NOT NULL REFERENCES asset ON DELETE CASCADE,
  file      TEXT NOT NULL,
  standard  TEXT NOT NULL,
  content   TEXT NOT NULL CHECK (json_valid(content)),  -- the readable part
  original  TEXT NOT NULL,
  UNIQUE (asset_id, file)
) STRICT;

-- Assets with such files were read before this table existed. Read them once more.
INSERT INTO job (asset_id)
  SELECT id FROM asset
  WHERE state = 'current' AND (members LIKE '%.xml"%' OR members LIKE '%.qmd"%')
  ON CONFLICT DO NOTHING;

CREATE INDEX dataset_name ON dataset (name COLLATE NOCASE);

-- The R*Tree finds what lies in a window. For questions about all footprints, such as their
-- common extent or the largest ones, an ordinary table is many times faster.
ALTER TABLE footprint_part ADD COLUMN west REAL NOT NULL DEFAULT 0;
ALTER TABLE footprint_part ADD COLUMN south REAL NOT NULL DEFAULT 0;
ALTER TABLE footprint_part ADD COLUMN east REAL NOT NULL DEFAULT 0;
ALTER TABLE footprint_part ADD COLUMN north REAL NOT NULL DEFAULT 0;
UPDATE footprint_part SET (west, south, east, north) =
  (SELECT west, south, east, north FROM footprint_index i WHERE i.id = footprint_part.id);
