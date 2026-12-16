# Training

**Status:** Planned; no implementation or executable check exists here yet.

Future training recipes must pin inputs, code, dependencies and random state and produce retained model identity and evaluation evidence.

## Scored fine-tune on the synthetic set (L116)

### What the run proves

`train.py` fine-tunes a multi-label topic classifier on the synthetic set from `synthetic.py` and scores it on a held-out split. A finished run covers each step of the training loop:
- the data splits;
- the model trains on CPU with fixed seeds;
- the score is computed;
- a repeat run with the same seed gives metrics equal within 1e-6.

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
- `--data <file.jsonl>` replaces the synthetic set with rows `{"id", "text", "labels"}`.
- The run writes, all under `--out`:
  - `score.json`;
  - `run.log`;
  - `checkpoint/`.
- **Never commit anything from `--out`.**

### score.json

| field | holds |
|---|---|
| `metrics` | per-topic precision, recall and F1; micro and macro F1; the eval row count |
| `threshold` | the probability cut-off for a positive |
| `repeat_tolerance` | 1e-6, absolute, per metric value |
| `seeds` | the training and data seeds, threads, deterministic algorithms |
| `config_sha256` | the sha256 of the config file |
| `data_digest` | the digest of the rows used |
| `data_source` | `generator` or `file` (`--data`) |
| `eval_ids` | the ids of the held-out rows |
| `train_rows` | the number of training rows |
| `step_losses` | the loss at each training step |
| `model_identity` | the model id, the sha256 of each file in `[model].source`, and `weights_loaded` |
| `versions` | Python, torch and transformers |
| `elapsed_s` | the elapsed time, in seconds |
| `checkpoint_bytes` | the checkpoint size, in bytes |

- **To check a repeat:** run twice with the same config into two new directories. Compare the two `metrics` blocks; every value must match within 1e-6.
- **Design and test map:** see `docs/ai-ml/L116-scored-finetune.md`.
