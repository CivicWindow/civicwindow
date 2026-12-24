# Training

**Status:** A dry run and a scored fine-tune exist, with tests. No model is chosen.

`dry_run.py` trains on weak labels, which cover the nine topics of v0 only. Its model has thirteen outputs, and the four that v1 adds have no positive row there. It computes no score.

Future training recipes must pin inputs, code, dependencies and random state and produce retained model identity and evaluation evidence.

## Scored fine-tune on the synthetic set

### What the run proves

`train.py` fine-tunes a multi-label topic classifier on the synthetic set from `synthetic.py` and scores it on a validation split. A finished run covers each step of the training loop:
- the data splits;
- the model trains with fixed seeds;
- the score is computed;
- a repeat run on the CPU with the same seed is checked against it: each metric must match within 1e-6. A test does this on a tiny model (T-8b). For two runs of your own it is done by hand, as the point "To check a repeat" says. No command does it.

**What the score means.** On the synthetic set, the score proves the training loop works, not model quality. A real quality score needs reviewed real labels, and this run doesn't use them. Don't quote these numbers as a model result.

ModernBERT-base is the loop's test vehicle, not the chosen model.

### What it needs

- **The training environment:** the locked environment of this project (`pyproject.toml`, `uv.lock`).
- **A local copy of the model files** under `ml/checkpoints/L110/source/ModernBERT-base/`. They aren't in git. `[model].source` in `config_ft1.toml` names this folder, relative to `ml/`.
- **No network.** The model and tokenizer load with `local_files_only=True`, and the tests block network access.

### How to run it

Run the commands from `ml/training/`, with the Hugging Face hub offline (`HF_HUB_OFFLINE=1`).

**Tests:**

```
uv run --locked --offline pytest -p no:cacheprovider tests/test_train.py tests/test_training_env.py
```

- No test reads model weights. The smoke tests build a tiny randomly initialised model from the local `config.json`.
- They load the real tokenizer from the local copy. They read `config.json`, `tokenizer.json`, `tokenizer_config.json` and `special_tokens_map.json`.
- **The tests skip if the local tiny-model files are missing; a skip is not a pass.**

**The fine-tune:**

```
uv run --locked --offline python train.py --config config_ft1.toml --out <new dir>
```

- `--out` must name a directory that doesn't exist yet, outside the repository. An existing directory, or one inside the repository, is refused.
- `--data <file.jsonl>` replaces the synthetic set with rows `{"id", "text", "labels"}`. A file in which no row has one of the four topics that v1 adds is refused.
- `--train-seed <n>` replaces the training seed of the config, for runs that differ only in that seed. The split into training and validation rows stays the same. `seeds` in `score.json` has the seed that was used.
- **Rows whose texts repeat stay on one side of the split.** Texts that differ only in case, signs, numbers, names of months or one letter count as repeats; a text made up only of numbers and names of months keeps its months. Names of weekdays do part two texts, and so can a letter written onto a number (5a) or a word of one letter that only one of them has. A sign is read as a space, so U.S.A. and USA part too. Where nothing repeats in this sense, the split goes row by row.
- `--split-only` prints counts on the split as one JSON line and stops: nothing is trained or written. `eval_rows_exact_in_train` and `eval_rows_near_in_train` must be 0. `eval_texts` says how many different texts the validation rows have, with all repeats counted once. `topics_without_a_train_row` says how many of the thirteen topics have no training row. `--out` is still asked for, but its path isn't checked and the directory isn't made. It counts a `--data` file even if a run would refuse it for having no row of the four topics that v1 adds.
- The run writes, all under `--out`:
  - `score.json`;
  - `resources.json`;
  - `run.log`;
  - `checkpoint/`.
- **Never commit anything from `--out`.** `checkpoint_reference.json` in this folder is not from there. It was written for the repository and repeats some values of a run's `score.json` in a form of its own, with hashes, sizes, seeds and versions, and no weights, record id or score.

**One sample record** from a finished run:

```
uv run --locked --offline python train.py --config <its settings file> --out <its directory> --show-sample
```

Here `--out` names the folder of a finished run, so the rule on a new directory above is for training runs. It loads the checkpoint offline, trains and writes nothing, and prints one JSON line: a made-up record, its `label` (the topic with the highest probability), its `confidence` (that probability), each topic's probability, the threshold of the settings file, the topics that reach it (there may be none) and the sha256 of the model file. Each probability is for its own topic: they do not add up to 1, and none is calibrated. The output shows that the checkpoint works, not how good the model is. The command compares the sha256 of the settings file with `config_sha256` in the run's `score.json` and refuses another file. The same file with other line ends is taken.

### Fine-tune on the reviewed labels

Three settings files are for the rows that `ml/labelling/build_rows.py` makes from the reviewed labels. They differ only in the epochs and the learning rate:

| file | epochs | learning rate |
|---|---|---|
| `config_labels_1.toml` | 10 | 5.0e-5 |
| `config_labels_2.toml` | 5 | 5.0e-5 |
| `config_labels_3.toml` | 10 | 2.0e-5 |

```
uv run --locked --offline python train.py --config config_labels_1.toml --data <rows.jsonl> --out <new dir>
```

- **The score is a validation score.** The builder leaves out every held-out record. The run splits 40 validation rows off from the rest. The held-out records are not scored here.
- **The settings were fixed before the first run** and are compared on the validation rows only. So the best of the three scores is a little too good.
- **Read each topic's score together with `eval_rows_per_topic`.** 40 rows over thirteen topics is little for each topic.
- **Read the score beside `baseline`.** A model that isn't better than that rule has learned little.
- **They are pipeline runs on ModernBERT-base,** not a model choice.
- **The runs on the reviewed labels:** `checkpoint_reference.json` names the checkpoint of the chosen one. The figures are in `docs/ai-ml/L116-scored-finetune.md`. They are provisional, because no person has confirmed the labels yet.

### score.json

| field | holds |
|---|---|
| `metrics` | per-topic precision, recall and F1; micro and macro F1; the eval row count |
| `score_kind` | `validation`: the rows are split off from the rows the run is given |
| `threshold_table` | for each threshold from 0.1 to 0.9: the metrics, precision and recall over all topics, the share of results below it, and the rows left without a topic. A threshold picked from the validation rows looks too good on those same rows |
| `baseline` | the most frequent topic of the training rows, and the metrics of a rule that always names it |
| `eval_rows_per_topic` | the number of validation rows for each topic |
| `checkpoint_files` | the sha256 of each file in `checkpoint/` |
| `threshold` | the probability cut-off for a positive |
| `repeat_tolerance` | 1e-6, absolute, per metric value |
| `seeds` | the training and data seeds, threads, deterministic algorithms |
| `config_sha256` | the sha256 of the config file |
| `data_digest` | the digest of the rows used |
| `data_source` | `generator` or `file` (`--data`) |
| `eval_ids` | the ids of the validation rows |
| `train_rows` | the number of training rows |
| `step_losses` | the loss at each training step |
| `model_identity` | the model id, the sha256 of each file in `[model].source`, and `weights_loaded` |
| `versions` | Python, torch and transformers |
| `elapsed_s` | the elapsed time, in seconds |
| `checkpoint_bytes` | the checkpoint size, in bytes |

- **To check a repeat:** run twice on the CPU, with the same config and the same seed, into two new directories. The two hashes of `model.safetensors` in `checkpoint_files` must be equal, and every value in `metrics` must match within 1e-6. Two runs that score zero everywhere show nothing by their scores.
- **One call before the model:** a training run and `--show-sample` call `torch.exp` on one element right after they set the thread count. A first loss can differ from one process to the next: measured on one computer, in 40 new processes without the call one gave another first loss, in 40 with it none did. That is too few to show that the call is the reason, and which call goes wrong is not known.
- **Design and test map:** see `docs/ai-ml/L116-scored-finetune.md`.
