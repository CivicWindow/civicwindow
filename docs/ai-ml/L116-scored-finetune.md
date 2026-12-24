# L116: the scored first fine-tune on the synthetic set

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
  - Both runs are done. All their scores are zero, so equal scores show little. The two trained models have the same sha256, which shows the repeat.

## Not covered

A score on held-out real records (later). What CI runs stands in `L116a-training-env.md`.
