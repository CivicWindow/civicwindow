# Manifest of the stored records

`manifest.csv` lists 1,040 of the stored public records, one row for each: 440 matters from the Legistar web API and 600 bills from Open States. It holds no title and no other text of a record. The records themselves stay on a local disk and are not published. `manifest_header.json` says what each column means. The two files are added in a change of their own, after this one.

`terms.csv` has one row for each source and client or state: what its terms say, where that was read and when, and one of three words, `permits`, `forbids` or `not found`. For Open States, `when` gives the day the terms took effect: the day the pages were saved is not recorded. This is not a legal review.

**The word answers** whether the source's own terms let its data be reused, passing it on included. [The page on Open States](../../../docs/data/OPENSTATES_SOURCE_NOTES.md) has no sentence of the terms on passing the data on: there `permits` rests on the public domain dedication, "unless otherwise noted", and on Open States making no copyright claim over its data.

- **`permits`** is what the source's own terms say about its data. It is not a finding of this project that a use is allowed. It says nothing about a state's own rights in its bill texts, which nobody here has read.
- **`not found` is not a permission.** It means that no terms were found in the pages read.

**The rights status** of a source's data is in two columns: `license` gives the license or the dedication that the pages read name, or `none found`, and `found` says what was read on copyright on the pages of Open States and of a client, if anything was. The web API's Examples page, which every Legistar row rests on, has the footer "© 2026 - Granicus"; the pages read do not say what it covers.

**The bills** come from six sessions, 100 from each: Wisconsin, Washington, Georgia and North Carolina 2023-2024, Texas 88th and Florida 2023. The ids of the bills with a title are sorted as text, and the bills at the positions floor(i * N / 100) for i from 0 to 99 are taken.

**The commands,** run in `ml/`:

- `python corpus/record_manifest.py bills --folder DIR --out FILE` writes the local file of the chosen bills.
- `python corpus/record_manifest.py make --corpus DIR --run-report FILE --bills FILE --out datasets/records` writes the manifest and its header. It doesn't overwrite them.
- `python corpus/record_manifest.py check --folder datasets/records` stops on a missing field, a field that isn't on the list, a column that stands twice, a source or client without a row in the terms table, a row that says `forbids`, a repeated id, and fewer than 1,000 rows. It names the first 20 places and the number of the others.

`check` needs only the files of this folder. The first two commands need the stored records.
