# 2. SQLite with R*Tree and FTS5, exact geometry in Shapely

**Status:** accepted, 2026-12-19

The catalogue is one SQLite file in WAL mode on a local disk of the host. R*Tree finds candidate footprints, Shapely tests exact shapes, FTS5 does text search. Only the server process writes.

**Why:** one file, no administration, and the catalogue needs only a few spatial predicates.

**Rejected:** loading SpatiaLite (GDAL already brings the library along, but loading it as an extension adds a failure point and its last release is from August 2023, for predicates we get from Shapely anyway); DuckDB (built for analysis, one writing process); PostGIS (too heavy to install).

**Consequence:** the file must never be placed on a network drive. WAL does not work there.
