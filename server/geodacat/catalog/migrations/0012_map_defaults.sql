-- Layouts carry no dataset references. Styles follow a dataset through moves.
CREATE TABLE map_template (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  document TEXT NOT NULL
) STRICT;

CREATE TABLE layer_style (
  dataset_id INTEGER PRIMARY KEY REFERENCES dataset ON DELETE CASCADE,
  style TEXT NOT NULL
) STRICT;

CREATE TRIGGER map_template_insert AFTER INSERT ON map_template BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_template', CAST(new.id AS TEXT), NULL,
      NULL FROM recording;
END;

CREATE TRIGGER map_template_update AFTER UPDATE ON map_template BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_template', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'name', old.name, 'document', old.document) FROM recording;
END;

CREATE TRIGGER map_template_delete AFTER DELETE ON map_template BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'map_template', CAST(old.id AS TEXT), NULL,
      json_object('id', old.id, 'name', old.name, 'document', old.document) FROM recording;
END;

CREATE TRIGGER layer_style_insert AFTER INSERT ON layer_style BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'layer_style', CAST(new.dataset_id AS TEXT), new.dataset_id,
      NULL FROM recording;
END;

CREATE TRIGGER layer_style_update AFTER UPDATE ON layer_style BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'layer_style', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'style', old.style) FROM recording;
END;

CREATE TRIGGER layer_style_delete AFTER DELETE ON layer_style BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'layer_style', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'style', old.style) FROM recording;
END;
