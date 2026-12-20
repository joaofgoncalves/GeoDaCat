-- What users add: tags, projects, edits and saved searches. The crawler never writes here (ADR 13).

-- Own words of the user about a dataset. NULL means: not edited, the scanned value counts.
CREATE TABLE edit (
  dataset_id   INTEGER PRIMARY KEY REFERENCES dataset ON DELETE CASCADE,
  title        TEXT,
  description  TEXT,
  theme        TEXT,     -- '' means: it has none, whatever was recognised
  year         INTEGER,  -- 0 means the same
  credit       TEXT,
  licence      TEXT,
  link         TEXT,
  changed_at   TEXT NOT NULL
) STRICT;

CREATE TABLE tag (
  id    INTEGER PRIMARY KEY,
  name  TEXT NOT NULL,
  key   TEXT NOT NULL UNIQUE  -- the name without capitals, so that "Água" and "água" are one
) STRICT;

CREATE TABLE dataset_tag (
  dataset_id  INTEGER NOT NULL REFERENCES dataset ON DELETE CASCADE,
  tag_id      INTEGER NOT NULL REFERENCES tag ON DELETE CASCADE,
  PRIMARY KEY (dataset_id, tag_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX dataset_tag_tag ON dataset_tag (tag_id);

-- Projects. They form a tree of their own, apart from the folders on disk.
CREATE TABLE collection (
  id           INTEGER PRIMARY KEY,
  uid          TEXT NOT NULL UNIQUE,
  parent_id    INTEGER REFERENCES collection ON DELETE CASCADE,
  name         TEXT NOT NULL,
  description  TEXT NOT NULL DEFAULT '',
  created_at   TEXT NOT NULL
) STRICT;
CREATE INDEX collection_parent ON collection (parent_id);

CREATE TABLE collection_item (
  collection_id  INTEGER NOT NULL REFERENCES collection ON DELETE CASCADE,
  dataset_id     INTEGER NOT NULL REFERENCES dataset ON DELETE CASCADE,
  PRIMARY KEY (collection_id, dataset_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX collection_item_dataset ON collection_item (dataset_id);

CREATE TABLE saved_search (
  id          INTEGER PRIMARY KEY,
  name        TEXT NOT NULL,
  query       TEXT NOT NULL CHECK (json_valid(query)),
  place       TEXT NOT NULL CHECK (json_valid(place)),  -- by permanent ids, unlike the query
  view        TEXT NOT NULL CHECK (json_valid(view)),
  created_at  TEXT NOT NULL
) STRICT;

-- Changes that belong together and can be undone together.
CREATE TABLE change_batch (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,  -- a number is never used twice
  made_at    TEXT NOT NULL,
  what       TEXT NOT NULL,
  detail     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(detail)),
  undone_at  TEXT
) STRICT;
CREATE TABLE change_row (
  id          INTEGER PRIMARY KEY,
  batch_id    INTEGER NOT NULL REFERENCES change_batch ON DELETE CASCADE,
  place       TEXT NOT NULL,  -- the table
  row_key     TEXT NOT NULL,
  dataset_id  INTEGER,
  before      TEXT CHECK (json_valid(before))  -- NULL: there was no such row
) STRICT;
CREATE INDEX change_row_batch ON change_row (batch_id);
CREATE INDEX change_row_key ON change_row (place, row_key);
CREATE INDEX change_row_dataset ON change_row (dataset_id) WHERE dataset_id IS NOT NULL;
-- The batch that is open now. Without a row here, nothing is recorded.
CREATE TABLE recording (batch_id INTEGER NOT NULL) STRICT;

-- Numbers of datasets can be used again, so nothing may remember a dataset that is gone.
CREATE TRIGGER change_row_dataset_gone AFTER DELETE ON dataset BEGIN
  DELETE FROM change_row WHERE dataset_id = old.id;
END;

-- edit
CREATE TRIGGER edit_insert AFTER INSERT ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(new.dataset_id AS TEXT), new.dataset_id,
      NULL FROM recording;
END;
CREATE TRIGGER edit_update AFTER UPDATE ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'title', old.title, 'description', old.description,
      'theme', old.theme, 'year', old.year, 'credit', old.credit,
      'licence', old.licence, 'link', old.link, 'changed_at', old.changed_at) FROM recording;
END;
CREATE TRIGGER edit_delete AFTER DELETE ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'title', old.title, 'description', old.description,
      'theme', old.theme, 'year', old.year, 'credit', old.credit,
      'licence', old.licence, 'link', old.link, 'changed_at', old.changed_at) FROM recording;
END;

-- tag
CREATE TRIGGER tag_insert AFTER INSERT ON tag BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'tag', CAST(new.id AS TEXT), NULL,
      NULL FROM recording;
END;
CREATE TRIGGER tag_update AFTER UPDATE ON tag BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'tag', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'name', old.name, 'key', old.key) FROM recording;
END;
CREATE TRIGGER tag_delete AFTER DELETE ON tag BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'tag', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'name', old.name, 'key', old.key) FROM recording;
END;

-- dataset_tag
CREATE TRIGGER dataset_tag_insert AFTER INSERT ON dataset_tag BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'dataset_tag', new.dataset_id || '-' || new.tag_id, new.dataset_id,
      NULL FROM recording;
END;
CREATE TRIGGER dataset_tag_update AFTER UPDATE ON dataset_tag BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'dataset_tag', old.dataset_id || '-' || old.tag_id, old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'tag_id', old.tag_id) FROM recording;
END;
CREATE TRIGGER dataset_tag_delete AFTER DELETE ON dataset_tag BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'dataset_tag', old.dataset_id || '-' || old.tag_id, old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'tag_id', old.tag_id) FROM recording;
END;

-- collection
CREATE TRIGGER collection_insert AFTER INSERT ON collection BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'collection', CAST(new.id AS TEXT), NULL,
      NULL FROM recording;
END;
CREATE TRIGGER collection_update AFTER UPDATE ON collection BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'collection', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'uid', old.uid, 'parent_id', old.parent_id, 'name', old.name,
      'description', old.description, 'created_at', old.created_at) FROM recording;
END;
CREATE TRIGGER collection_delete AFTER DELETE ON collection BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'collection', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'uid', old.uid, 'parent_id', old.parent_id, 'name', old.name,
      'description', old.description, 'created_at', old.created_at) FROM recording;
END;

-- collection_item
CREATE TRIGGER collection_item_insert AFTER INSERT ON collection_item BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'collection_item', new.collection_id || '-' || new.dataset_id, new.dataset_id,
      NULL FROM recording;
END;
CREATE TRIGGER collection_item_update AFTER UPDATE ON collection_item BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'collection_item', old.collection_id || '-' || old.dataset_id, old.dataset_id,
      json_object('collection_id', old.collection_id, 'dataset_id', old.dataset_id) FROM recording;
END;
CREATE TRIGGER collection_item_delete AFTER DELETE ON collection_item BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'collection_item', old.collection_id || '-' || old.dataset_id, old.dataset_id,
      json_object('collection_id', old.collection_id, 'dataset_id', old.dataset_id) FROM recording;
END;

-- saved_search
CREATE TRIGGER saved_search_insert AFTER INSERT ON saved_search BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'saved_search', CAST(new.id AS TEXT), NULL,
      NULL FROM recording;
END;
CREATE TRIGGER saved_search_update AFTER UPDATE ON saved_search BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'saved_search', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'name', old.name, 'query', old.query, 'place', old.place,
      'view', old.view, 'created_at', old.created_at) FROM recording;
END;
CREATE TRIGGER saved_search_delete AFTER DELETE ON saved_search BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'saved_search', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'name', old.name, 'query', old.query, 'place', old.place,
      'view', old.view, 'created_at', old.created_at) FROM recording;
END;

-- What a search sees has two parts. `number` stands for the datasets, which take a moment to load,
-- `marks` for tags, projects and texts, which change often and load at once.
ALTER TABLE revision ADD COLUMN marks INTEGER NOT NULL DEFAULT 1;
DROP TRIGGER revision_dataset_changed;
CREATE TRIGGER revision_dataset_changed AFTER UPDATE ON dataset
  WHEN (old.uid, old.asset_id, old.name, old.kind, old.format, old.present, old.crs_code, old.crs_name,
        old.geometry_type, old.pixel_size, old.position, old.theme, old.year, old.sort_name)
    IS NOT (new.uid, new.asset_id, new.name, new.kind, new.format, new.present, new.crs_code,
        new.crs_name, new.geometry_type, new.pixel_size, new.position, new.theme, new.year, new.sort_name)
  BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER marks_text AFTER UPDATE OF indexed ON dataset WHEN new.indexed = 1
  BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER revision_edit_new AFTER INSERT ON edit BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_edit_changed AFTER UPDATE ON edit BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_edit_gone AFTER DELETE ON edit BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER marks_tag_new AFTER INSERT ON tag BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_tag_changed AFTER UPDATE ON tag BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_tag_gone AFTER DELETE ON tag BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_dataset_tag_new AFTER INSERT ON dataset_tag BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_dataset_tag_changed AFTER UPDATE ON dataset_tag BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_dataset_tag_gone AFTER DELETE ON dataset_tag BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_collection_new AFTER INSERT ON collection BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_collection_changed AFTER UPDATE ON collection BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_collection_gone AFTER DELETE ON collection BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_collection_item_new AFTER INSERT ON collection_item BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_collection_item_changed AFTER UPDATE ON collection_item BEGIN UPDATE revision SET marks = marks + 1; END;
CREATE TRIGGER marks_collection_item_gone AFTER DELETE ON collection_item BEGIN UPDATE revision SET marks = marks + 1; END;
