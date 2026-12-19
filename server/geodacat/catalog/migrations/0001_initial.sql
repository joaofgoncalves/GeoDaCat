-- Scanned facts only. What users add (tags, projects, edits) gets tables of its own later,
-- linked by id, so that a rescan can never overwrite it.

CREATE TABLE source (
  id          INTEGER PRIMARY KEY,
  uid         TEXT NOT NULL UNIQUE,
  path        TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name        TEXT NOT NULL,
  include     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(include)),
  exclude     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(exclude)),
  max_depth   INTEGER CHECK (max_depth >= 0),
  online      INTEGER NOT NULL DEFAULT 1 CHECK (online IN (0, 1)),
  created_at  TEXT NOT NULL
) STRICT;

CREATE TABLE folder (
  id         INTEGER PRIMARY KEY,
  source_id  INTEGER NOT NULL REFERENCES source ON DELETE CASCADE,
  parent_id  INTEGER REFERENCES folder ON DELETE CASCADE,
  path       TEXT NOT NULL COLLATE NOCASE,  -- relative to the source, '' for the source itself
  name       TEXT NOT NULL,
  UNIQUE (source_id, path)
) STRICT;
CREATE INDEX folder_parent ON folder (parent_id);

-- What lies on disk: one file, a file with its companions, or a folder such as a .gdb.
CREATE TABLE asset (
  id           INTEGER PRIMARY KEY,
  uid          TEXT NOT NULL UNIQUE,
  source_id    INTEGER NOT NULL REFERENCES source ON DELETE CASCADE,
  folder_id    INTEGER NOT NULL REFERENCES folder ON DELETE CASCADE,
  path         TEXT NOT NULL COLLATE NOCASE,  -- relative to the source
  name         TEXT NOT NULL,
  format       TEXT NOT NULL,
  members      TEXT NOT NULL CHECK (json_valid(members)),
  size         INTEGER NOT NULL,
  modified_at  TEXT NOT NULL,
  signature    TEXT NOT NULL,  -- names, sizes and dates of all members; a change means: read again
  fingerprint  TEXT,           -- start and end of the content; recognises a file that was moved
  state        TEXT NOT NULL CHECK (state IN
                 ('waiting', 'current', 'unreadable', 'not-spatial', 'cloud-only', 'missing')),
  problem      TEXT,
  read_at      TEXT,
  UNIQUE (source_id, path)
) STRICT;
CREATE INDEX asset_folder ON asset (folder_id);
CREATE INDEX asset_state ON asset (state);
CREATE INDEX asset_fingerprint ON asset (fingerprint) WHERE fingerprint IS NOT NULL;

-- One layer, raster or table inside an asset.
CREATE TABLE dataset (
  id             INTEGER PRIMARY KEY,
  uid            TEXT NOT NULL UNIQUE,
  asset_id       INTEGER NOT NULL REFERENCES asset ON DELETE CASCADE,
  layer          TEXT NOT NULL,  -- '' when the asset holds one nameless dataset
  name           TEXT NOT NULL,
  kind           TEXT NOT NULL CHECK (kind IN ('vector', 'raster', 'table')),
  format         TEXT NOT NULL,
  present        INTEGER NOT NULL DEFAULT 1 CHECK (present IN (0, 1)),
  crs_code       TEXT,
  crs_name       TEXT,
  crs_wkt        TEXT,
  placement      TEXT NOT NULL CHECK (placement IN
                   ('placed', 'doubtful', 'no-crs', 'implausible', 'empty', 'none')),
  geometry_type  TEXT,
  feature_count  INTEGER,
  width          INTEGER,
  height         INTEGER,
  band_count     INTEGER,
  pixel_size     REAL,  -- metres on the ground, for filtering across coordinate systems
  facts          TEXT NOT NULL CHECK (json_valid(facts)),
  UNIQUE (asset_id, layer)
) STRICT;
CREATE INDEX dataset_kind ON dataset (kind, format);
CREATE INDEX dataset_crs ON dataset (crs_code);

-- A footprint across the 180th meridian has a part on each side.
CREATE TABLE footprint_part (
  id          INTEGER PRIMARY KEY,
  dataset_id  INTEGER NOT NULL REFERENCES dataset ON DELETE CASCADE,
  shape       BLOB NOT NULL  -- WGS84 polygon as WKB
) STRICT;
CREATE INDEX footprint_part_dataset ON footprint_part (dataset_id);

CREATE VIRTUAL TABLE footprint_index USING rtree (id, west, east, south, north);
-- Virtual tables take no part in ON DELETE CASCADE.
CREATE TRIGGER footprint_part_deleted AFTER DELETE ON footprint_part BEGIN
  DELETE FROM footprint_index WHERE id = old.id;
END;

CREATE TABLE scan_run (
  id           INTEGER PRIMARY KEY,
  source_id    INTEGER NOT NULL REFERENCES source ON DELETE CASCADE,
  started_at   TEXT NOT NULL,
  finished_at  TEXT,
  outcome      TEXT CHECK (outcome IN ('complete', 'partial', 'offline', 'interrupted')),
  counts       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(counts)),
  problems     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(problems))  -- folders that could not be listed
) STRICT;
CREATE INDEX scan_run_source ON scan_run (source_id, started_at);

-- Assets that still have to be read. A finished job is deleted.
CREATE TABLE job (
  asset_id  INTEGER PRIMARY KEY REFERENCES asset ON DELETE CASCADE,
  priority  INTEGER NOT NULL DEFAULT 0,  -- higher goes first
  attempts  INTEGER NOT NULL DEFAULT 0,
  running   INTEGER NOT NULL DEFAULT 0 CHECK (running IN (0, 1))
) STRICT;
CREATE INDEX job_next ON job (running, priority DESC, asset_id);

CREATE TABLE setting (
  key    TEXT PRIMARY KEY,
  value  TEXT NOT NULL CHECK (json_valid(value))
) STRICT;
