-- Web services stand among the sources (ADR 19). What the user chose about one is kept here as
-- JSON: the layers, the credit line, the levels of map tiles. Empty for folders and databases.
ALTER TABLE source ADD COLUMN service TEXT CHECK (service IS NULL OR json_valid(service));
-- Services can stand in groups with names that the user gives them.
ALTER TABLE source ADD COLUMN shelf TEXT NOT NULL DEFAULT '';
