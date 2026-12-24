# L116: the scored first fine-tune

**Status:** It uses the environment, the lock and the commands of `L116a-training-env.md`. Nothing new is pinned.

## What the run proves

On the synthetic set, the score proves the loop works, not model quality. The texts are built from per-label cue words, so a high F1 is expected. A score on held-out real records comes later.

ModernBERT-base is the loop's test vehicle, not the model choice.

`train.py --show-sample` prints what a finished run's checkpoint says on one made-up record: it shows that the checkpoint works, not how good it is (T-33).

## Design

```
synthetic.generate(seed,size) ─► data.split(seed) ─► train rows ─► tokenizer + model (local, offline)
   or --data <jsonl>                     │                          │ fixed seeds, plain torch loop
                                         └─► eval rows ────────────►│ predict ─► score.score() ─► score.json
                                                                    └─► checkpoint/, run.log (all under --out)
```

| file | role |
|---|---|
| `ml/training/train.py` | `main(argv)`: `--config`, `--out` and the optional `--data`, `--train-seed`, `--split-only` and `--show-sample`; config schema; seeds; plain torch loop (AdamW, BCE-with-logits); model identity; outputs |
| `ml/training/data.py` | `split(rows, seed, eval_size)`, which keeps rows with repeated texts on one side, `split_counts(train, eval_rows)`, `text_groups(rows)`, `multi_hot(labels)`, `load_rows(path)` |
| `ml/training/score.py` | `score(y_true, y_prob, threshold)`: per-topic precision, recall and F1, micro and macro F1, and eval rows; `threshold_table` for the choice of a threshold; `compare` for the 1e-6 repeat check |
| `ml/training/config_ft1.toml` | `[model]` with num_labels, `[data]` with eval_size 18, `[train]`, `[score]` |
| `ml/training/config_labels_1.toml` to `_3.toml` | the settings for the reviewed labels: eval_size 40, CPU; they differ in epochs and learning rate |
| `ml/training/tests/test_train.py` | T-1 to T-8b and T-10 to T-34 |
| `ml/training/tests/test_checkpoint_reference.py` | what the repository alone can show of `checkpoint_reference.json`: its keys, the hash of the settings file, the values that the settings fix and the form of its hashes |
| `ml/training/checkpoint_reference.json` | the checkpoint of the chosen run on the reviewed labels: code, settings, data, seeds and file hashes |
| `ml/training/README.md` | the run section |

- **Model source:** `[model].source` resolves against `ml/`, not the working directory.
- **The out dir must be new and outside the clone.** `score.json` and `run.log` open with mode `x`.

## score.json

| field | AC | holds |
|---|---|---|
| `metrics` | 1 | `per_topic` (precision, recall, f1), `micro_f1`, `macro_f1`, `eval_rows` |
| `score_kind`, `threshold_table`, `baseline`, `eval_rows_per_topic` | 1 | `validation`; the figures for thresholds from 0.1 to 0.9; the simple rule; the validation rows for each topic |
| `checkpoint_files` | 2 | the sha256 of each file in `checkpoint/` |
| `repeat_tolerance` | 2 | 1e-6, absolute, per metric value |
| `seeds` | 2 | seed, threads, deterministic_algorithms, data_seed |
| `model_identity` | 3 | `id`, `source_files` (sha256 of each file in `[model].source`), `weights_loaded` |
| `config_sha256`, `data_digest`, `data_source`, `eval_ids`, `train_rows`, `step_losses` | — | the run's inputs |
| `versions` | — | python, torch, transformers |
| `elapsed_s`, `checkpoint_bytes` | — | the time of the run in seconds, and the size of `checkpoint/` in bytes |

## AC map

| AC | tests | the two runs on the synthetic set (T-9) |
|---|---|---|
| 1: precision, recall and macro F1 per topic on a validation split | T-2, T-4, T-8, T-31 | both metrics blocks |
| 2: repeat within a stated tolerance | T-5, T-8b | `score.compare` on the two runs, 1e-6, and equal hashes of the two trained models |
| 3: the model identity is recorded | T-8 | `model_identity` with every source file's sha256 |

## Running it

- **Tests:** F-T3 with the command `pytest -p no:cacheprovider`.
  - No test reads model weights.
  - The tests with the tiny model read the L110 copy's `config.json` and its three tokenizer files (`tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json`).
  - T-8 loads that tokenizer with `local_files_only=True` and wraps it as `train.local_model` does. It hashes those four files, not the weights (`weights_loaded: false`).
  - If any of the four is missing, those tests skip and name the file. A skip there means the L110 copy is missing; it is not a pass.
- **T-9, the runs on the synthetic set:** F-T3 with the command `python train.py --config config_ft1.toml --out <new dir>`, twice, into two new dirs.
  - Both runs are done. All their scores are zero, so equal scores show little. The two trained models have the same sha256, so those two runs came out equal.

## The runs on the reviewed labels

**Provisional: made on labels no person has confirmed yet.** This holds for every figure in this section.

- **It is a validation score.** Its 40 rows were split off from the 138 rows that the builder made of the 200 training records. The 100 held-out records were neither trained on nor scored.
- **The labels come from two AI reviews,** those of the 40 rows too. A person's review of the held-out records was still open when these runs were made.
- **The score is a little too good,** because the settings were picked from three by this same score.
- **40 rows are few.** For a topic with a single validation row, one right or wrong answer moves macro F1 by up to 0.08. A topic without a validation row counts as 0 in macro F1, in all runs alike.
- **Some titles say nothing.** Of the 200 training records, 9 have only a number as their title.
- **No title is on both sides.** None of the 40 stands among the rows trained on, not letter for letter, and not with only its numbers in digits, its month names or one letter changed, as `data.py` compares them. A title made up only of numbers and names of months keeps its months. Titles much alike can still be parted, for example by numbers written as words, names of weekdays, a letter written onto a number (5a), a word of one letter that only one of them has, a letter that makes a word the name of a month (Marsh and March), and signs inside a word (U.S.A. and USA).
- These are small pipeline runs on ModernBERT-base and not a claim of quality.
- **Three earlier runs are not used.** They had the same data, seed and starting weights, so their first training step had to give the same loss, whatever the settings. It didn't. `train.py` was then changed, and the three settings ran again. The scores of the earlier runs were known by then. The data and the settings stayed the same.

### The three settings

All three used the seed 1116, the CPU and the threshold 0.5.

**Provisional: made on labels no person has confirmed yet.**

| Settings file | Epochs | Learning rate | Macro F1 | Micro F1 | Minutes |
|---|---|---|---|---|---|
| `config_labels_1.toml` | 10 | 5.0e-5 | 0.3094 | 0.5600 | 5.4 |
| `config_labels_2.toml` | 5 | 5.0e-5 | 0.2753 | 0.4557 | 2.8 |
| `config_labels_3.toml` | 10 | 2.0e-5 | 0.3022 | 0.5000 | 5.3 |

**The chosen run is `config_labels_1.toml`.** The run was chosen by this rule: the highest macro F1, and if another run is less than 0.02 below it, the one with fewer epochs, then the one with the lower number. It makes the choice repeatable. It doesn't show that one setting is better. The rule was written down before the first training run on these labels and has not been changed since. The record of that is not part of this repository, so a reader cannot check it here. When the rule was applied to the new runs, their scores and those of the three earlier runs were known.

**Provisional, beside a simple rule** that always names the most frequent topic of the training rows: on the same 40 rows the chosen run has a higher macro F1 and a higher micro F1.

The figures of that rule and those for single topics are left out while the person's review of the held-out records is open.

### The repeat

**Provisional, like the figures above.** With the changed `train.py`, the chosen settings ran twice on one computer, on the same data and with the same seed. Both runs have the same `model.safetensors`, sha256 `3e355f49454557e8605235845564674a6e73df637278146dfa3301cfdf5fd5e1`. The `score.json` files of the two runs differ in one line only, `elapsed_s`, the time of the run. So each score in `metrics` is the same in both, and agrees to two decimals too. That doesn't show that the change to `train.py` is the reason. The two files stay outside the repository, as `ml/training/README.md` says for everything that a run writes.

### One made-up record

**Provisional, like the figures above.** `train.py --show-sample` on the checkpoint of the chosen run printed for "the council will review a proposal on rent and parking": label `government_elections`, confidence 0.1857. Topics at or above the threshold of 0.5: none. So this label counts as uncertain. The confidence is the probability of that one topic, and it isn't calibrated. Two calls printed the same line.

### Which checkpoint it is

`ml/training/checkpoint_reference.json` has the code commit, the settings, the hashes of the data and of each checkpoint file, the seeds and the versions. The weights aren't in the repository. `config_sha256` is the hash of the settings file as the run read it, with Windows line ends.

### Record of the model

The sections are those that the [documentation standard](../../governance/DOCUMENTATION_STANDARD.md) names for a model.

| Section | This checkpoint |
|---|---|
| Model Details | ModernBERT-base with an output for each of the thirteen topics, fine-tuned by `ml/training/train.py`. Files, hashes and versions are in `ml/training/checkpoint_reference.json` |
| Intended Use | To show that the training works on real records and that the chosen run could be repeated on one computer. It is not a model choice |
| Factors | The thirteen topics. Their single figures are left out, as said above. No other grouping was looked at |
| Metrics | Precision, recall and F1 for each topic, and micro and macro F1, at the threshold 0.5 |
| Evaluation Data | The 40 validation rows. The 100 held-out records are for issue #34 |
| Training Data | The other 98 rows: titles of public Legistar records, with labels from two AI reviews. The titles aren't in the repository |
| Quantitative Analyses | The table and the comparison above |
| Ethical Considerations | No person has confirmed the labels, and the model learns their mistakes too |
| Caveats and Recommendations | The points at the top of this section. The figures are provisional. |

## What issue #33 asks for, and where it is

| Issue #33 | Where |
|---|---|
| "one documented command in ml/ trains the model" | `ml/training/README.md`, "Fine-tune on the reviewed labels" |
| "and writes a checkpoint and a metrics file" | `run` in `ml/training/train.py` writes `checkpoint/` and `score.json`. The runs above did |
| "the checkpoint outputs a label and a confidence for a sample record" | `show_sample` in `ml/training/train.py`, and "One made-up record" above |
| "a second run on the same data and seed gives the same metrics to two decimals" | "The repeat" above |
| "the training scripts" | `train.py`, `data.py` and `score.py` in `ml/training` |
| "the settings file" | `ml/training/config_labels_1.toml` |
| "and the checkpoint reference merged into ml/training" | `ml/training/checkpoint_reference.json` |
| "record the dataset version, seed and settings" | the same file: `data`, `data_file_sha256`, `data_digest`, `train_rows`, `seeds`, `settings_file` |
| "using the Python environment locked in L133" | **Not as worded.** L133 (issue #50) locked `ml/uv.lock`. The training project has a lock of its own, `ml/training/uv.lock`, with the same Python version, 3.12, and other versions of torch and transformers. Each run uses that lock, by `uv run --locked` |
| "on the reviewed training records" | **Open.** Two AI models reviewed the 200 training records. Whether a person has to confirm these labels is not decided yet |

## Not covered

A score on held-out real records (later). What CI runs stands in `L116a-training-env.md`.
