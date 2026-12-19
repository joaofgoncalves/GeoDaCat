# 10. Searches work on a copy of the columns in memory

**Status:** accepted, 2026-12-20

The server keeps the searchable columns of all datasets as numpy arrays: source, kind, format, CRS, theme, year, pixel size, position, and the bounds of every footprint part. Filters, counts, sorting and the map are calculated there. SQLite finds words (FTS5), delivers the shapes of footprints that need an exact test, and the rows that are shown.

**Why:** one change of a filter needs about ten counts over all matches, the order, and the map. As SQL questions that took several hundred milliseconds with 100,000 datasets. On arrays it takes a few. The R\*Tree stays for questions from outside the server.

**How it stays correct:** triggers raise a number in the table `revision` with every change a search could see. Before each search the number is compared, and the copy is loaded again when it differs. While a scan is running, a copy may be used for a moment longer, at most 3 seconds.

**Rejected:** a table per facet (slow to keep up to date during a scan); DuckDB beside SQLite (a second copy on disk and another library).
