-- When the data are from, as ISO: a day, a month, a year, or a period such as 2001/2010. Old
-- entries get theirs when they are indexed again; until then their year and day count.
ALTER TABLE dataset ADD COLUMN dated TEXT;

-- The word of the user, in the same form. '' says that there is no date. `year` goes with it, and
-- counts alone in what was edited before.
ALTER TABLE edit ADD COLUMN dated TEXT;

DROP TRIGGER edit_update;
CREATE TRIGGER edit_update AFTER UPDATE ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'title', old.title, 'description', old.description,
      'theme', old.theme, 'year', old.year, 'dated', old.dated, 'credit', old.credit,
      'licence', old.licence, 'link', old.link, 'aside', old.aside, 'changed_at', old.changed_at)
    FROM recording;
END;
DROP TRIGGER edit_delete;
CREATE TRIGGER edit_delete AFTER DELETE ON edit BEGIN
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'edit', CAST(old.dataset_id AS TEXT), old.dataset_id,
      json_object('dataset_id', old.dataset_id, 'title', old.title, 'description', old.description,
      'theme', old.theme, 'year', old.year, 'dated', old.dated, 'credit', old.credit,
      'licence', old.licence, 'link', old.link, 'aside', old.aside, 'changed_at', old.changed_at)
    FROM recording;
END;

DROP TRIGGER revision_dataset_changed;
CREATE TRIGGER revision_dataset_changed AFTER UPDATE ON dataset
  WHEN (old.uid, old.asset_id, old.name, old.kind, old.format, old.present, old.crs_code, old.crs_name,
        old.geometry_type, old.pixel_size, old.position, old.theme, old.year, old.dated, old.acquired,
        old.sort_name, old.aside)
    IS NOT (new.uid, new.asset_id, new.name, new.kind, new.format, new.present, new.crs_code,
        new.crs_name, new.geometry_type, new.pixel_size, new.position, new.theme, new.year, new.dated,
        new.acquired, new.sort_name, new.aside)
  BEGIN UPDATE revision SET number = number + 1; END;

-- Climate files know the time that they cover. They are read once more to learn it.
UPDATE asset SET signature = '' WHERE id IN (SELECT asset_id FROM dataset WHERE format = 'NetCDF');
