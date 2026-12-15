# Weak labels

**Status:** Taxonomy v0 is "Proposed. Not approved", so every weak label is provisional.

`weak_labels.py` gives each record provisional taxonomy v0 topic labels from the rules in `weak_label_rules_v0_r2.json`. It never uses a model. A reviewer confirms or corrects every label in stage 3.2.

## Procedure

1. **Inputs.** You need three things:
   - a records copy folder holding `<client>/matters.jsonl` and its `SHA256SUMS.txt`;
   - the rules file `weak_label_rules_v0_r2.json`;
   - the taxonomy file `ml/taxonomy/civic-topics-v0.md`.
2. **Run** `python ml/labelling/weak_labels.py run --copy <copy> --sums <copy>/SHA256SUMS.txt --out <out>`.
   - `<out>` must be empty or new.
   - `<out>` must be on a file system that can make hard links. NTFS can; FAT32 and exFAT can't.
   - The command checks every file in the sums file first. On a mismatch it exits 3 and writes nothing.
   - A refused rule, taxonomy, record or out folder exits 2 and names the rule, the line or the id, never the text.
   - Exit codes:
     - 0: all three outputs are written.
     - 1: the file system of `<out>` can't make hard links.
     - 2: a refused input (rules, taxonomy, records, out folder), a failed listing of the copy or a failed write.
     - 3: a sums file or a listed file that can't be read, or a file that doesn't match the sums file.
   - If the write fails, the command removes the files it made. If it can't remove one, delete that file by hand before the next run.
3. **Outputs.** Three files, holding no record text:
   - `weak_labels.jsonl`: one line per record with `id` (`<client>-<MatterId>`), `client`, `labels` (sorted ids), `fired` (sorted rule ids) and `queue_reason`.
   - `review_queue.csv`: `id,client,queue_reason`, one row per record. Every weak label is reviewed (taxonomy :18).
   - `weak_labels_header.json`: the copy folder name; the sha256 of the sums, rules and taxonomy files; and counts per label, per queue reason and per client.
4. **Queue reasons.**
   - `no_rule`: no rule fired.
   - `category_only`: only source-category rules fired.
   - `keyword_only`: only keyword rules fired.
   - `agree`: both kinds fired, and they share at least one label.
   - `conflict`: both kinds fired, and they share no label.
   - Keyword rules match whole words, case-folded. A rule on `MatterName` reads `MatterTitle` when `MatterName` is null.
   - Source-category rules fire only when the whole field value (`MatterTypeName` in the current rules) equals a listed value, ignoring case and extra spaces.
5. **How it feeds 3.2.** The review joins `weak_labels.jsonl` to the local corpus file `corpus.jsonl` on `id`.
   - The join gives `label_batch.py`'s items reader the fields it requires: `id`, `text` (the corpus title) and `source` (the client).
   - `label_batch.py` itself is not edited.
6. **Privacy rule.** Titles and record text stay in `handoff/local/` and are never staged. The three outputs here hold ids, labels, rule ids and counts only. A report quotes counts and sha256s, never a title.
