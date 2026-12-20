-- The files that a GIS project uses, by their full path in lower case. Whether the catalogue knows
-- them is looked up when somebody asks.
CREATE TABLE project_layer (
  dataset_id  INTEGER NOT NULL REFERENCES dataset ON DELETE CASCADE,
  path        TEXT NOT NULL,
  inside      TEXT NOT NULL,  -- the layer in that file, '' when it is not said
  PRIMARY KEY (dataset_id, path, inside)
) STRICT, WITHOUT ROWID;
CREATE INDEX project_layer_path ON project_layer (path);
