"""Whether somebody has worked with a dataset, so that its entry must not go without a word."""

# For a query in which `d` is the dataset.
WORKED_WITH = """(
  EXISTS (SELECT 1 FROM dataset_tag WHERE dataset_id = d.id)
  OR EXISTS (SELECT 1 FROM collection_item WHERE dataset_id = d.id)
  OR EXISTS (SELECT 1 FROM edit WHERE dataset_id = d.id)
  OR EXISTS (SELECT 1 FROM own_place WHERE dataset_id = d.id)
  OR EXISTS (SELECT 1 FROM layer_style WHERE dataset_id = d.id)
  OR d.uid IN (
    SELECT coalesce(one.value, layer.value ->> '$.dataset')
    FROM map_content JOIN json_each(document, '$.layers') layer
    LEFT JOIN json_each(layer.value, '$.datasets') one
    WHERE coalesce(one.value, layer.value ->> '$.dataset') IS NOT NULL))"""
