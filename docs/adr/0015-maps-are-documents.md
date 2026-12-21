# 15. A map is one document in the catalogue

**Status:** accepted, 2026-12-20

A map of the composer is one JSON document in the table `map_content`. Its name stands apart in `map`. Pydantic models in `composer/model.py` describe it, and the types of the web interface are generated from them.

**Why one document:** the browser changes a map many times a minute and needs all of it at once. Tables for layers, frames and elements would have to be put together and taken apart for every step, without any question that needs them apart. Which maps use a dataset is answered by looking into the documents (`json_each`), as there are hundreds of maps at most, not by a second table that could disagree with them.

**Why in the catalogue:** backups then hold the maps too, and layers point to the permanent ids of datasets, so they survive moves and repairs. Pictures such as logos will be kept there as well, up to 5 MB each (M17).

**Rules**

- Creating, copying, renaming and deleting a map go through `changes.recorded`, so that they can be undone from the list of changes.
- Saving the content does not. The composer saves by itself after every step, and a hundred such steps would push everything else out of the list. The composer has its own undo, in the browser, as long as the map is open.
- That is why name and content are two tables: undoing a new name must not bring back an old content. Making a map can be undone only until it is saved for the first time, because nothing could bring the work back. Deleting can always be undone.
- The document holds only what the program can draw. A new ability brings its fields along, each with a default, so that older documents stay valid. Unknown fields are refused instead of lost.
- Every save names the revision it is based on. If the map has changed since, the answer is 409 and the composer asks whether to load the other version or to keep this one as a copy.
- `version` in the document rises only when older documents need changing, not for new fields with a default. They are changed when they are loaded, never in a migration of the database, so that a map in an old backup works too.

**In projects (since 1.0):** a map lies in one project at most (`map.project_id`), like a document in a folder, while data can be used in many. The project stands beside the name and not in the document, so that moving a map can be undone without touching its content. Removing a project leaves its maps.

**Who may do what:** as for the rest of the catalogue (ADR 12). Others on the network may make and export maps. With "Allow changes only from this computer" they may look at saved maps and export them. The questions that only draw something are `POST` because they carry a document; they belong into `QUESTIONS` in `api/security.py`.

**Not chosen:** files of their own beside the data (GeoDaCat never writes there) and QGIS projects as the format (they hold far more than the composer can keep, and would be damaged by saving).
