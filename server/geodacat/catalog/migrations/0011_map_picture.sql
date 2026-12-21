-- Only decoded pixels prepared by a reader. Originals never enter the catalogue.
CREATE TABLE map_picture (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  map_id INTEGER NOT NULL REFERENCES map ON DELETE CASCADE,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  pixels TEXT NOT NULL
) STRICT;
CREATE INDEX map_picture_owner ON map_picture(map_id);
CREATE TRIGGER map_picture_insert AFTER INSERT ON map_picture BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_picture', CAST(new.id AS TEXT), NULL, NULL FROM recording;
END;
CREATE TRIGGER map_picture_delete AFTER DELETE ON map_picture BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_picture', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'map_id', old.map_id, 'width', old.width,
         'height', old.height, 'pixels', old.pixels) FROM recording;
END;
