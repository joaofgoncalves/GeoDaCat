-- A map lies in one project at most, like a document in a folder. Without its project it stays.
ALTER TABLE map ADD COLUMN project_id INTEGER REFERENCES collection ON DELETE SET NULL;
CREATE INDEX map_project ON map (project_id);

DROP TRIGGER map_update;
CREATE TRIGGER map_update AFTER UPDATE ON map BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'uid', old.uid, 'name', old.name, 'created_at', old.created_at,
      'project_id', old.project_id) FROM recording;
END;
DROP TRIGGER map_delete;
CREATE TRIGGER map_delete AFTER DELETE ON map BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'uid', old.uid, 'name', old.name, 'created_at', old.created_at,
      'project_id', old.project_id) FROM recording;
END;
