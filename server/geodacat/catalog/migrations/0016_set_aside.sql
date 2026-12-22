-- What is hardly map data: plots, scans and photos, and 3D models without any sign of a place, such
-- as those made for printing. A guess from the facts, so it is right for old entries at once.
ALTER TABLE dataset ADD COLUMN aside INTEGER NOT NULL GENERATED ALWAYS AS (CASE
  WHEN position = 'picture' THEN 1
  WHEN format IN ('Wavefront OBJ', 'PLY', 'STL', 'glTF') AND position = 'missing'
    AND crs_code IS NULL AND crs_name IS NULL AND crs_wkt IS NULL
    AND facts ->> '$.offset' IS NULL AND NOT coalesce(facts ->> '$.has_coordinates', 1) THEN 1
  ELSE 0 END) VIRTUAL;

-- The word of the user: 1 keeps it out of the results, 0 keeps it in. NULL: the guess counts.
ALTER TABLE edit ADD COLUMN aside INTEGER;

DROP TRIGGER edit_update;
CREATE TRIGGER edit_update AFTER UPDATE ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'title', old.title, 'description', old.description,
      'theme', old.theme, 'year', old.year, 'credit', old.credit, 'licence', old.licence,
      'link', old.link, 'aside', old.aside, 'changed_at', old.changed_at) FROM recording;
END;
DROP TRIGGER edit_delete;
CREATE TRIGGER edit_delete AFTER DELETE ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'title', old.title, 'description', old.description,
      'theme', old.theme, 'year', old.year, 'credit', old.credit, 'licence', old.licence,
      'link', old.link, 'aside', old.aside, 'changed_at', old.changed_at) FROM recording;
END;

DROP TRIGGER revision_dataset_changed;
CREATE TRIGGER revision_dataset_changed AFTER UPDATE ON dataset
  WHEN (old.uid, old.asset_id, old.name, old.kind, old.format, old.present, old.crs_code, old.crs_name,
        old.geometry_type, old.pixel_size, old.position, old.theme, old.year, old.sort_name, old.aside)
    IS NOT (new.uid, new.asset_id, new.name, new.kind, new.format, new.present, new.crs_code,
        new.crs_name, new.geometry_type, new.pixel_size, new.position, new.theme, new.year,
        new.sort_name, new.aside)
  BEGIN UPDATE revision SET number = number + 1; END;
