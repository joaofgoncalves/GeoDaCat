-- Maps of the composer (ADR 15). The name is apart from the content, because only steps such as
-- renaming go into the list of changes. The composer saves the content by itself all the time, and
-- undoing a new name must not bring back an old content.
CREATE TABLE map (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- a number is never used twice
  uid         TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  created_at  TEXT NOT NULL
) STRICT;

CREATE TABLE map_content (
  map_id      INTEGER PRIMARY KEY REFERENCES map ON DELETE CASCADE,
  document    TEXT NOT NULL CHECK (json_valid(document)),
  revision    INTEGER NOT NULL DEFAULT 1,  -- counts how often it was saved
  changed_at  TEXT NOT NULL
) STRICT;

-- map
CREATE TRIGGER map_insert AFTER INSERT ON map BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map', CAST(new.id AS TEXT), NULL,
      NULL FROM recording;
END;
CREATE TRIGGER map_update AFTER UPDATE ON map BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'uid', old.uid, 'name', old.name, 'created_at', old.created_at)
      FROM recording;
END;
CREATE TRIGGER map_delete AFTER DELETE ON map BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'uid', old.uid, 'name', old.name, 'created_at', old.created_at)
      FROM recording;
END;

-- map_content. Saving is never recorded, so there is no trigger for updates.
CREATE TRIGGER map_content_insert AFTER INSERT ON map_content BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_content', CAST(new.map_id AS TEXT), NULL,
      NULL FROM recording;
END;
CREATE TRIGGER map_content_delete AFTER DELETE ON map_content BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_content', CAST(old.map_id AS TEXT), NULL,
      json_object('map_id', old.map_id, 'document', old.document, 'revision', old.revision,
      'changed_at', old.changed_at) FROM recording;
END;

-- What users keep and no search shows. Only backups by schedule ask for it, to see whether
-- anything is new.
ALTER TABLE revision ADD COLUMN kept INTEGER NOT NULL DEFAULT 1;
CREATE TRIGGER kept_map_new AFTER INSERT ON map BEGIN UPDATE revision SET kept = kept + 1; END;
CREATE TRIGGER kept_map_changed AFTER UPDATE ON map BEGIN UPDATE revision SET kept = kept + 1; END;
CREATE TRIGGER kept_map_gone AFTER DELETE ON map BEGIN UPDATE revision SET kept = kept + 1; END;
CREATE TRIGGER kept_map_saved AFTER UPDATE ON map_content BEGIN UPDATE revision SET kept = kept + 1; END;
CREATE TRIGGER kept_saved_search_new AFTER INSERT ON saved_search BEGIN UPDATE revision SET kept = kept + 1; END;
CREATE TRIGGER kept_saved_search_changed AFTER UPDATE ON saved_search BEGIN UPDATE revision SET kept = kept + 1; END;
CREATE TRIGGER kept_saved_search_gone AFTER DELETE ON saved_search BEGIN UPDATE revision SET kept = kept + 1; END;
