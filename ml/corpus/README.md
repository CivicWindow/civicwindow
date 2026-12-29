## Sample corpus from the records copy

`build_corpus.py build --copy <copy> --sums <copy>/SHA256SUMS.txt --out <out>` builds the sample corpus from a local records copy. It makes no live pull and no network call.

- **Inputs:** the copy folder (`<client>/matters.jsonl`, `run_report.json`, `SHA256SUMS.txt`). Every file listed in the sums file is checked first. On a mismatch the command exits 3 and writes nothing.
- **What it keeps:**
  - the nine `MATTER_FIELDS` of `ml/sources/legistar.py`, plus `id` (`<client>-<MatterId>`), `client` and `title`;
  - the title is `MatterName`, or `MatterTitle` when `MatterName` is missing or blank. In the title, each run of whitespace becomes one space, and none is left at either end; the nine fields stay as the source has them. The 29 characters that count as whitespace are listed in `TITLE_SPACE_CODES`. A record with neither is kept and counted as null-title;
  - records are ordered by client, then MatterId. A duplicate id within a client exits 2 and names the id only.
- **Privacy scan:** before any write, a key-like value (40 or more of `A-Z a-z 0-9 _ -`) or a `token=` value exits 2. The message names the id and the field, never the value.
- **Outputs** (`<out>` must be empty or new):
  - `corpus.jsonl`: the records, with text. It stays local and is never staged. The command refuses an `<out>` inside the repository.
  - `corpus_manifest.csv`: `id,client,title_sha256`.
  - `corpus_counts.json`: counts per client, the null-title count, the count of titles that the cleaning changed, and the total.
  - `corpus_header.json`: the copy folder name; the sha256 of the sums file, `run_report.json` and `build_corpus.py`; and the sha256 of the id list.
- **Writing:** the four outputs are written together through `ml/labelling/_atomic_write.py`, all or none. A failed write leaves none of them behind, and `<out>` is removed if the command made it. The file system of `<out>` must support hard links; without them the command exits 1 and writes nothing. If a failed write cannot remove a file it made, the next run into that folder is refused: delete that file by hand.
- Only `corpus.jsonl` holds text. A report may quote the other three files, but never `corpus.jsonl` or any title.

## Title lengths in tokens

`title_lengths.py --corpus <corpus.jsonl> --tokenizer <tokenizer.json> --limits <n> [<n> ...]` counts the length in tokens of the `title` of each record in a corpus file, with the tokenizer's special tokens counted and no cut, and prints numbers only: the count of titles, the count of records without a title, the smallest, median, 90th, 95th and 99th percentile and largest length, for each limit the count of titles longer than it, and the sha256 of the corpus file and of the tokenizer file. It reads the two local paths and nothing else: it makes no network call, loads no tokenizer by name, writes no file, and never prints or stores a title or a record id. A refused input exits 2 with one line, which never holds a title. It needs the `tokenizers` package, which the ml project lists only in its `conversion` extra, for Linux, so it runs only in an environment that has the package.

## State bills

`state_bills.py` reads the bills of six state sessions, and their links, from stored Open States bulk files. The files, their sha256 and the sessions stand in `SOURCES`. The title is cleaned by the same rule as the corpus. For the manifest, only the members with the bills and with the links are opened, because others hold people's names. `check` also reads the ids and the addresses in the two members with the versions of the bills and the links to their text.

`python corpus/state_bills.py check --folder DIR`

For each file, the command prints its name, its state and its session, the names of the columns that it doesn't use, and these counts, among others: missing titles, repeated ids, repeated bill numbers, titles with some signs of a wrong encoding, and bills without a link. It also prints how many bills have a link to their text, and the forms of the source addresses: N stands for each run of digits, and the values of a query are left out. A form is named only if at least two bills and at least one in a hundred of the session's bills have it, ten at most; the others are counted. The command prints no title field and no id field, and an address only in its form. A form keeps the letters of its address, so a named one can show words. The bulk files stay local and are never committed.

The public manifest of the stored records is made by `record_manifest.py`; see `ml/datasets/records/README.md`.
