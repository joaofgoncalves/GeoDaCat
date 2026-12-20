-- Point clouds, 3D models, and later CAD and projects. SQLite cannot change a CHECK of a table that
-- exists. Writing the new text is the documented way when no row can break the new rule.
PRAGMA writable_schema = ON;
UPDATE sqlite_schema SET sql = replace(sql, 'kind IN (''vector'', ''raster'', ''table'')',
    'kind IN (''vector'', ''raster'', ''table'', ''pointcloud'', ''mesh'', ''cad'', ''project'')')
  WHERE type = 'table' AND name = 'dataset';
PRAGMA writable_schema = RESET;

-- Where data lies that does not say so itself. Given by users, so the crawler only reads it.
CREATE TABLE own_place (
  dataset_id  INTEGER PRIMARY KEY REFERENCES dataset ON DELETE CASCADE,
  crs         TEXT,  -- makes sense of the coordinates in the file
  crs_name    TEXT,
  ring        TEXT CHECK (json_valid(ring)),  -- or an area drawn on the map: [[lon, lat], ...]
  position    TEXT NOT NULL CHECK (position IN ('located', 'doubtful')),
  changed_at  TEXT NOT NULL
) STRICT;
CREATE TRIGGER revision_own_place_new AFTER INSERT ON own_place BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_own_place_changed AFTER UPDATE ON own_place BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER revision_own_place_gone AFTER DELETE ON own_place BEGIN UPDATE revision SET number = number + 1; END;
CREATE TRIGGER own_place_insert AFTER INSERT ON own_place BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'own_place', CAST(new.dataset_id AS TEXT), new.dataset_id,
      NULL FROM recording;
END;
CREATE TRIGGER own_place_update AFTER UPDATE ON own_place BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'own_place', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'crs', old.crs, 'crs_name', old.crs_name,
      'ring', old.ring, 'position', old.position, 'changed_at', old.changed_at) FROM recording;
END;
CREATE TRIGGER own_place_delete AFTER DELETE ON own_place BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'own_place', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'crs', old.crs, 'crs_name', old.crs_name,
      'ring', old.ring, 'position', old.position, 'changed_at', old.changed_at) FROM recording;
END;
