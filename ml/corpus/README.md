## Sample corpus from the records copy (T-029, L112b)

`build_corpus.py build --copy <copy> --sums <copy>/SHA256SUMS.txt --out <out>` builds the sample corpus from the PM's records copy. It makes no live pull and no network call.

- **Inputs:** the copy folder (`<client>/matters.jsonl`, `run_report.json`, `SHA256SUMS.txt`). Every file listed in the sums file is checked first. On a mismatch the command exits 3 and writes nothing.
- **What it keeps:**
  - the nine `MATTER_FIELDS` of `ml/sources/legistar.py`, plus `id` (`<client>-<MatterId>`), `client` and `title`;
  - the title is `MatterName`, or `MatterTitle` when `MatterName` is null. A record with neither is kept and counted as null-title;
  - records are ordered by client, then MatterId. A duplicate id within a client exits 2 and names the id only.
- **Privacy scan:** before any write, a key-like value (40 or more of `A-Z a-z 0-9 _ -`) or a `token=` value exits 2. The message names the id and the field, never the value.
- **Outputs** (`<out>` must be empty or new):
  - `corpus.jsonl`: the records, with text. It stays local under `handoff/local/L112_corpus/` and is never staged.
  - `corpus_manifest.csv`: `id,client,title_sha256`.
  - `corpus_counts.json`: counts per client, the null-title count and the total.
  - `corpus_header.json`: the copy folder name; the sha256 of the sums file, `run_report.json` and `build_corpus.py`; and the sha256 of the id list.
- Only `corpus.jsonl` holds text. A report may quote the other three files, but never `corpus.jsonl` or any title.
