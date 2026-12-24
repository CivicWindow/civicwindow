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
python labelling/join_items.py lead-labels --split split_300.csv --labels labels_300.jsonl --taxonomy taxonomy/civic-topics-v1.md --first FILE --first-time UTC --second FILE --second-time UTC --settled FILE --out DIR
```

- `--first` and `--second` are the two filled sheets, each with the time of its review, such as `2026-12-24T09:00:00Z`.
- `--settled` is a CSV file with the columns `client,id,labels`. Write a row for each record whose blind answer differed from the labels file, with the labels that were settled. The labels file must hold them already. The command sees the labels file only as it is now: if a label was changed to the person's answer and the row is missing here, it can't notice that. Only a count against the labels file as it was shows it.

It writes `lead_labels_100.jsonl`, one row for each held-out record:

| field | holds |
|---|---|
| `client`, `id` | the record |
| `blind_labels` | the person's answer, as topic ids in taxonomy order; empty for `none` |
| `settled_labels` | the labels that count, as in the labels file |
| `reviewed_at` | the time of the review, in UTC |

The command stops if a record is missing or stands in the wrong sheet, if the cell `labels` is empty or unclear, if a row under the header has text past the last column or under a column that the sheet doesn't have, or if an answer differs from the labels file and isn't settled. A line that has text but no record is refused too. Blank extra cells are no fault. On a record's line, the cells `number` and `title` are not read: a second answer typed there is not noticed. No message names a record.

**Never commit the sheets or the files that these commands write.** They stay under `handoff/local/`.
