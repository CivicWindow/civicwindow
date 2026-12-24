# Reviewed labels

**Status:** Taxonomy v1 is "Proposed. Not approved". The reviewed labels are tied to it by its sha256.

A reviewer reads each selected record beside its weak labels and the [taxonomy v1](../taxonomy/civic-topics-v1.md) definitions, then records the topics that apply and a decision. This page gives the format of the two files that hold the result:

- `labels_300.jsonl`: one row per record.
- `labels_300_header.json`: the hashes that tie the labels to their inputs.

`check_labels.py` checks the rows. `build_rows.py` reads both files and a split file (columns `client,id,split,second_review`) to build training rows. It leaves out every record that the split holds out, and it stops without a split.

Neither file holds record text, and neither is committed.

## Rows: `labels_300.jsonl`

Each line is one JSON object with exactly these six keys.

| key | value |
|---|---|
| `id` | the record id, as in `selection.csv` |
| `client` | the client, as in `selection.csv` |
| `labels` | a list of v1 topic ids with no repeat; empty for `none_fits` |
| `label_source` | `reviewed` |
| `decision` | `confirm`, `correct` or `none_fits` |
| `reason_code` | one code from the list below, or null for `confirm` |

`labels` holds reviewed labels only. Weak labels are kept in their own file.

An invented example:

```json
{"id": "example-1", "client": "example", "labels": ["housing", "zoning"], "label_source": "reviewed", "decision": "correct", "reason_code": "topic_missed"}
```

## Decisions

Choose the labels first: every v1 topic that applies, or none. The labels then settle the decision.

| reviewed labels | decision | `reason_code` |
|---|---|---|
| none, whatever the weak labels say | `none_fits` | one `none_fits` code |
| at least one, same set as the weak labels | `confirm` | null |
| at least one, different from the weak labels | `correct` | one `correct` code |

## Reason codes

A `correct` or `none_fits` row has exactly one code, as a string, from its own decision's list.

| decision | code | meaning |
|---|---|---|
| `correct` | `weak_label_wrong` | A weak label doesn't apply and was removed. None was added. |
| `correct` | `topic_missed` | A topic that applies was missing from the weak labels and was added. None was removed. |
| `correct` | `wrong_and_missed` | At least one weak label was removed and at least one topic was added. |
| `none_fits` | `no_v0_topic` | The title makes the subject clear, and no topic of the taxonomy covers it. |
| `none_fits` | `title_unclear` | The title doesn't say enough to choose a topic. |

`check_labels.py` holds the same list. Change both together.

## Header: `labels_300_header.json`

One JSON object with exactly these five keys. Each value is a full sha256, taken by command and not typed.

| key | sha256 of |
|---|---|
| `labels_sha256` | `labels_300.jsonl`, once it is final |
| `selection_sha256` | `selection.csv` |
| `join_header_sha256` | the join's `join_header.json` |
| `weak_labels_header_sha256` | the weak labels' `weak_labels_header.json` |
| `taxonomy_sha256` | `ml/taxonomy/civic-topics-v1.md`, with LF line ends |

- `build_rows.py` and the evaluation harness read `taxonomy_sha256` and stop if it isn't v1's; the harness also stops if `labels_sha256` is not that of the pinned label file. The other three are for tracing.
- If the labels change after the header is written, write the header again.
- `select_sample.py` never replaces an earlier `selection.csv`. If its out folder already holds one, it exits 1 and changes nothing. Use a new folder for a new selection.

## After the labels: split, compare, publish

Four more commands work on the 300 selected records. Each writes new files only: it exits 2 and writes nothing if an output already exists, and 1 if the out folder's file system cannot make hard links. No message holds an id or a title; a fault in a row names its line.

**`join_items.py split --corpus corpus.jsonl --out DIR`** reads the local corpus only. It draws the 300 records from the titled ones with the method and seed of `select_sample.py` (300, seed 115), then draws the held-out 100 and the second-review 30. It writes three files into a new folder under `handoff/local/`:

- `split_300.csv`: the columns `client,id,split,second_review`. `split` is `held_out` for 100 records and `train` for 200. `second_review` is `yes` for 30 of the held-out records and `no` for the rest.
- `split_header.json`: the method, the seeds, the Python version, and the sha256 of `corpus.jsonl` (`corpus_sha256`), of the selection and of `split_300.csv`.
- `second_review_sheet.csv`: the 30 records for the second review, numbered, with their client, id and title and an empty `labels` column.

Records whose simplified titles are equal go to the same side, except a title with no letter or digit, which is a group of its own. Simplifying ignores case, reads each number as 0 and each punctuation mark as a space. Titles that say the same thing in other words are not found. Before you publish, compare `corpus_sha256` in `split_header.json` with `corpus_sha256` in the join's `join_header.json`; no command compares them, and if they differ, stop, because the split and the join read different corpus files. `selection_sha256` must equal the one in the labelled 300's `selection_header.json`. The sheet holds titles, so it stays under `handoff/local/` and is never committed.

**`check_labels.py add-topics --labels FILE --weak FILE --first FILE --second FILE --decisions FILE --taxonomy civic-topics-v1.md --new-topic ID [--new-topic ID ...] --out FILE`** joins the topics of a later pass to the settled labels and writes a new labels file. `--first` and `--second` are the two reviews of that pass, which give new topics only. As with `compare`, each row of `--second` that has no labels carries `none_code`. `--decisions` has a row for each record where they differ, and for each record with `local_services` that gets a new topic, with `id`, `client`, `final` (the new topics that stand) and `removed` (`[]` or `["local_services"]`). Where the two reviews agree, `final` has to be what they give. A record with a new topic becomes `correct`, with `topic_missed`, or with `wrong_and_missed` if one of its weak labels is no longer among its labels. Every other row is written as it was. Write the header again for the new labels file.

**`check_labels.py compare --labels FILE --second FILE --taxonomy civic-topics-v1.md --out FILE [--split split_300.csv]`** reads two labels files that, without `--split`, must hold the same ids. The second file's rows with no labels carry `none_code`, one of the two `none_fits` codes; its rows with labels carry none. A row of the first file that has `none_code` is checked in the same way. It writes `id`, `client`, `first`, `second` (sorted topic ids) and `same` for each record, sorted by client and id, and prints how many records agree, how many differ, and for each topic how often only one side gave it. With `--split` it takes only the 30 records of the second review from the first file, and the second file holds these 30 and no other. It refuses a split that `publish` would refuse. With or without `--split` it prints `labels_shared`, the topics that both sides gave, added up over the records, and `labels_total`, the different topics that either side gave. A record to which neither side gave a topic counts as 1 in both. The counts are those of the two files as they stood in that run, and `labels_sha256` in the printout names the file given as `--labels`. Settling differences, or a person's answers, can change that file, and the counts of an earlier run stay those of the earlier file. For counts that belong to the published rows, `compare` is run on the file that `publish` is given; `labels_sha256` is then the same in both printouts. Counts from a run after a settling include what was settled, so they do not say how two reviews agreed on their own.

**`check_labels.py publish --labels FILE --split split_300.csv --taxonomy civic-topics-v1.md --model NAME [--model NAME ...] --second-reviewer ai-review-data-lead [--person-review FILE] --out FILE`** writes the published rows: `id`, `client`, `labels` (sorted), `split` and `reviewed_by`. `reviewed_by` lists the models in the order given and, for the 30 `second_review` rows, then `ai-review-data-lead`, the mark of the second review, which an AI model of the Data lead's team makes without seeing a label. With `--person-review`, the file that `lead-labels` writes, the 100 `held_out` rows end with `person-review-project-owner`, the mark for a person's review. Give the option only after a person has reviewed these records: the command does not check it. The labels that `publish` writes are the settled ones. The `--person-review` file has to agree with the labels file, and it holds all 100 `held_out` records and no other. Without the option no row has that mark. The decision, reason code and title are left out. It refuses a labels file in which no row has one of the four topics that v1 adds, or in which no row has one of the other nine, a split without exactly 100 `held_out` rows and 30 `second_review` rows, a `second_review` row that is not `held_out`, any repeated name, and a `--model` name that is not `ai-review-` and a number, such as `ai-review-1`, because `publish` writes the name as it is typed. Run `publish` only after the second review of the 30: the command does not check it.

`publish` writes the labels of every record, and `compare` writes both sides of each record that it compares. For somebody who has seen one of these two files, a review of those records that is still to be given is not blind any more. The answer in [the review of the held-out records](README_lead_review.md) is given blind.

`split` prints counts only; its sha256 values are in `split_header.json`. `compare`, `add-topics` and `publish` print counts and the sha256 of each file they read or wrote, taken from the bytes themselves. Use those values for the dataset manifest; do not retype them. For `sha256.labels` in the manifest, take the value that `publish` prints as `published_sha256`, not `labels_sha256`, which is the hash of the file given as `--labels`. For the taxonomy, the manifest wants the sha256 of the file with LF line ends.
