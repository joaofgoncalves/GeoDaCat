-- Why a theme was recognised, and how sure that is.
ALTER TABLE dataset ADD COLUMN theme_why TEXT CHECK (json_valid(theme_why));

-- Words that users connect with a theme. An empty theme: the word says nothing.
CREATE TABLE theme_word (
  word TEXT PRIMARY KEY,  -- lower case, without accents and spaces
  shown TEXT NOT NULL,    -- as it was typed
  theme TEXT NOT NULL
) STRICT;

CREATE TRIGGER theme_word_insert AFTER INSERT ON theme_word BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'theme_word', new.word, NULL, NULL FROM recording;
END;

CREATE TRIGGER theme_word_update AFTER UPDATE ON theme_word BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'theme_word', old.word, NULL,
      json_object('word', old.word, 'shown', old.shown, 'theme', old.theme) FROM recording;
END;

CREATE TRIGGER theme_word_delete AFTER DELETE ON theme_word BEGIN
  UPDATE revision SET kept = kept + 1;
  INSERT INTO change_row (batch_id, place, row_key, dataset_id, before)
    SELECT batch_id, 'theme_word', old.word, NULL,
      json_object('word', old.word, 'shown', old.shown, 'theme', old.theme) FROM recording;
END;
