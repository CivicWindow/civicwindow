## Sample corpus from the records copy

`build_corpus.py build --copy <copy> --sums <copy>/SHA256SUMS.txt --out <out>` builds the sample corpus from a local records copy. It makes no live pull and no network call.

- **Inputs:** the copy folder (`<client>/matters.jsonl`, `run_report.json`, `SHA256SUMS.txt`). Every file listed in the sums file is checked first. On a mismatch the command exits 3 and writes nothing.
- **What it keeps:**
  - the nine `MATTER_FIELDS` of `ml/sources/legistar.py`, plus `id` (`<client>-<MatterId>`), `client` and `title`;
  - the title is `MatterName`, or `MatterTitle` when `MatterName` is missing or blank. In the title, each run of whitespace becomes one space, and none is left at either end; the nine fields stay as the source has them. The 29 characters that count as whitespace are listed in `TITLE_SPACE_CODES`. A record with neither is kept and counted as null-title;
  - records are ordered by client, then MatterId. A duplicate id within a client exits 2 and names the id only.
- **Privacy scan:** before any write, a key-like value (40 or more of `A-Z a-z 0-9 _ -`) or a `token=` value exits 2. The message names the id and the field, never the value.
- **Outputs** (`<out>` must be empty or new):
  - `corpus.jsonl`: the records, with text. It stays local and is never staged.
  - `corpus_manifest.csv`: `id,client,title_sha256`.
  - `corpus_counts.json`: counts per client, the null-title count, the count of titles that the cleaning changed, and the total.
  - `corpus_header.json`: the copy folder name; the sha256 of the sums file, `run_report.json` and `build_corpus.py`; and the sha256 of the id list.
- **Writing:** the four outputs are written together through `ml/labelling/_atomic_write.py`, all or none. A failed write leaves none of them behind, and `<out>` is removed if the command made it. The file system of `<out>` must support hard links; without them the command exits 1 and writes nothing. If a failed write cannot remove a file it made, the next run into that folder is refused: delete that file by hand.
- Only `corpus.jsonl` holds text. A report may quote the other three files, but never `corpus.jsonl` or any title.
