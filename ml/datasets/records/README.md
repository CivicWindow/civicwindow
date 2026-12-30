# Manifest of the stored records

`manifest.csv` lists 1,040 of the stored public records, one row for each: 440 matters from the Legistar web API and 600 bills from Open States, some of them resolutions. It holds no title and no other text of a record. The records themselves stay on a local disk and are not published. `manifest_header.json` says what each column means.

`terms.csv` has one row for each source and client or state: what its terms say, where that was read and when, and one of three words, `permits`, `forbids` or `not found`. For Open States, `when` gives the day the terms took effect: the day the pages were saved is not recorded. This is not a legal review.

**The word answers** whether the source's own terms let its data be reused, passing it on included. [The page on Open States](../../../docs/data/OPENSTATES_SOURCE_NOTES.md) has no sentence of the terms on passing the data on: there `permits` rests on the public domain dedication, "unless otherwise noted", and on Open States making no copyright claim over its data.

- **`permits`** is what the source's own terms say about its data. It is not a finding of this project that a use is allowed. It says nothing about a state's own rights in its bill texts, which nobody here has read.
- **`not found` is not a permission.** It means that no terms were found in the pages read.

**The rights status** of a source's data is in two columns: `license` gives the license or the dedication that the pages read name, or `none found`, and `found` says what was read on copyright on the pages of Open States and of a client, if anything was. The web API's Examples page, which every Legistar row rests on, has the footer "© 2026 - Granicus"; the pages read do not say what it covers.

**The bills** come from six sessions, 100 from each: Wisconsin, Washington, Georgia and North Carolina 2023-2024, Texas 88th and Florida 2023. The ids of the bills with a title are sorted as text, and the bills at the positions floor(i * N / 100) for i from 0 to 99 are taken.

**The link** of a bill is the first in text order of its links in the bulk file. Three states differ. For Georgia, the addresses of web services are passed over. For Texas and Washington, the link is written in the form of the present bill pages. For five states, one or two links were opened on 2026-12-25, and each showed its bill or resolution. Georgia's pages build themselves in the browser, so they were not checked in this way. No program here opens a link. For 6 of the 600 bills (6 of Florida), another bill of the same bulk file has the same link, so the page may show that other bill.

**The commands,** run in `ml/`:

- `python corpus/record_manifest.py bills --folder DIR --out FILE` writes the local file of the chosen bills.
- `python corpus/record_manifest.py make --corpus DIR --run-report FILE --bills FILE --out datasets/records` writes the manifest and its header. It doesn't overwrite them.
- `python corpus/record_manifest.py check --folder datasets/records` stops on a missing field, a field that isn't on the list, a column that stands twice, a source or client without a row in the terms table, a row that says `forbids`, a repeated id, a link that two rows have, and fewer than 1,000 rows. It names the first 20 places and the number of the others.

`check` needs only the files of this folder. The first two commands need the stored records.

## Record of the dataset

The sections are those that the [documentation standard](../../../governance/DOCUMENTATION_STANDARD.md) names for a dataset.

| Section | This dataset |
|---|---|
| Motivation | Labelling and training need real public records, and each one needs a known source, retrieval time and hash (issue #29). The AI/ML role made it for this project |
| Composition | 1,040 rows: 40 matters from each of eleven local governments in the Legistar web API, and 100 bills from each of six state sessions in Open States. A row has the columns that `manifest_header.json` explains, and none for a title, another text or a person's name. Two of the 440 matters have no title. The matters of `atlantaga` and `miamidade` are years older than the day they were retrieved. The rows are a selection and not all records of a source |
| Collection Process | Legistar: for each government, the 40 matters that had been changed last, retrieved from its web API on 2026-12-11. Open States: the bulk files of the six sessions, downloaded on 2026-12-03 (Wisconsin) and 2026-12-17 (the others). The rule for the 100 bills stands above. The times are in the column `retrieved_at` |
| Preprocessing/cleaning/labeling | The manifest has no labels. In the titles of the local files, each run of whitespace became one space. The SHA-256 of a row is taken over the record's line in the local file, so it shows a change in that file and not on the source's page. That line has the link as the bulk file gives it |
| Uses | It shows where each of its records came from and when it was retrieved. The SHA-256 of a row can be compared with the line in a local copy. The manifest has no text of a record, so it doesn't show what a record says. It grants no permission to reuse a record |
| Distribution | The manifest and the terms table are public with this repository. The records themselves are on a local disk and are not published. `terms.csv` says what was found on the terms of each source |
| Maintenance | `record_manifest.py make` runs the check and then writes the manifest and its header. It doesn't overwrite them. The header has the SHA-256 of the manifest, so a manifest whose rows were changed later doesn't fit its header any more, and `check` stops. A test runs `check` on the committed files. No command changes a single row. The version in the header is a fixed value in `record_manifest.py`, now 1 |
