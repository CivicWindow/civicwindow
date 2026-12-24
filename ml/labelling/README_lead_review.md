# The blind review of the held-out records

A held-out score needs a person's own answer to each of the 100 held-out records. The answer is given blind: the sheet shows a record's number, client, id and title, and no label. The topic definitions are in `taxonomy/civic-topics-v1.md`.

`join_items.py split` writes a sheet with 30 of the 100. Two more commands do the rest. Run them from `ml/`.

**The sheet of the other 70:**

```
python labelling/join_items.py rest-sheet --corpus corpus.jsonl --split split_300.csv --out DIR
```

It writes `held_out_rest_sheet.csv` in the form of the first sheet. The command takes no labels file. In the column `labels` the person writes topic ids with `;` between them, or `none`. All topics of a record go into that one cell.

**One file with all 100 answers:**

```
python labelling/join_items.py lead-labels --split split_300.csv --labels labels_300.jsonl --labels-before FILE --taxonomy taxonomy/civic-topics-v1.md --first FILE --first-time UTC --second FILE --second-time UTC --settled FILE --out DIR
```

- `--first` and `--second` are the two filled sheets, each with the time of its review, such as `2026-12-24T09:00:00Z`.
- `--labels-before` is the labels file as it was before any of these answers was settled: a copy, made and its sha256 noted before anything in the labels file is changed. While nothing is settled yet, it holds the same as `--labels`.
- `--settled` is a CSV file with the columns `client,id,labels`. Write a row for each record whose blind answer differed from the file of `--labels-before`, with the labels that were settled. The labels file must hold them already. The command compares the blind answers with the file of `--labels-before`: a row here for an answer that didn't differ is refused, and so is an answer that differed and has no row. If another file is given as the earlier one, the command may not notice that. With the file from after the settling, it refuses the rows that were settled for the blind answer, and if those rows are then taken out, the label error comes out too low. A refusal prints no sha256, so before a row is taken out, the sha256 of the file itself, beside the noted one, shows if it is the earlier file. A call that succeeds prints it as `labels_before_sha256`.

It writes `lead_labels_100.jsonl`, one row for each held-out record:

| field | holds |
|---|---|
| `client`, `id` | the record |
| `blind_labels` | the person's answer, as topic ids in taxonomy order; empty for `none` |
| `settled_labels` | the labels that count, as in the labels file |
| `differed` | `true` if the blind answer differed from the file of `--labels-before`, else `false` |
| `reviewed_at` | the time of the review, in UTC |

The command stops if a record is missing or stands in the wrong sheet, if the cell `labels` is empty or unclear, if a row under the header has text past the last column or under a column that the sheet doesn't have, if an answer differs from one of the two labels files and isn't settled, or if a settled row is for an answer that didn't differ from the file of `--labels-before`. A line that has text but no record is refused too. Blank extra cells are no fault. On a record's line, the cells `number` and `title` are not read: a second answer typed there is not noticed. No message names a record. For the answers that aren't settled, and for a settled row that is refused because the answer didn't differ, the message gives the file and the lines in it, and the header is line 1. In a spreadsheet program the line is the row, unless a cell in that row or in a row above it has a line break.

If a label was changed for a record whose blind answer agreed with the file of `--labels-before`, the command refuses either way: without a settled row for the record it counts the answer as one that differs and isn't settled, and with a row it counts the row as one for an answer that didn't differ. The call goes through again when the record has its earlier labels again in the file of `--labels` and has no row in the file of `--settled`.

When they succeed, both commands print the sha256 of each file they read.

**Never commit the sheets or the files that these commands write.** They stay under `handoff/local/`.
