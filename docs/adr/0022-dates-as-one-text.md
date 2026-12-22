# 22. When data are from is one text, and guesses are strict

**Status:** accepted, 2026-12-22.

People search by day, but few datasets know their day. Some know a month, many a year, and some cover a period.

**Decision**

- **One ISO text** says what is known: `2005-03-14`, `2005-03`, `2005`, `2001/2010`, or `2015-06-23/..` for what goes on. It stands in `dataset.dated`, the user's word in `edit.dated`. How exactly something is known can be read from the text, so no second column can contradict it. Search works out first and last days when it loads.
- **Names are read by numbers only.** Names of months would work in some languages and not in others. A number followed by a unit is a size, and years that belong to a name, such as Natura 2000 or ETRS 1989, are no dates.
- **What may mean two things says less.** `03-04-2005` is 2005. Six digits are a month only when something else names the same year.
- **Asking by day leaves out what is known only roughly**, says how many datasets that are, and offers to include them. Data that cover a known period are found by any day in it.

**Rejected**

- Two columns, first and last day: a year and a period of a whole year would look the same.
- Counting a dataset of 2005 for every day in 2005: a search for one day would return thousands that have nothing to do with it. The maintainer decided this on 2026-12-22.
- The date of the file as a stand-in: copying a file changes it. It has a switch of its own, "File changed".
