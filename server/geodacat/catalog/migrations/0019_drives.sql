-- Where drives were connected in a source at the last listing, relative to it ('' for the source
-- itself). On Linux a drive that is gone leaves an empty folder behind.
ALTER TABLE source ADD COLUMN drives TEXT NOT NULL DEFAULT '[]';
