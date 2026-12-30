# L116a: the training environment and its own lock

This page covers how to lock, install and use the training environment in `ml/training/`. This note writes no host path.

**Status:** In use, and kept by the AI/ML role. It belongs to L116 (issue #33).

## What it is

- **Its own project:** `ml/training/` is a standalone uv project, named `civicwindow-ml-training` in `ml/training/pyproject.toml`.
- **Its own lock:** `ml/training/uv.lock`.
- **Its libraries:** CPU torch, taken from the PyTorch CPU index, and transformers. pytest is in the `dev` group.
- **Its data:** without `--data`, `train.py` uses made-up rows from `synthetic.py`, which reads no file. Rows with real titles aren't in the repository, and a run gets their path as an argument. The output directory is an argument too, with no default.

## Separate from `ml/`

`ml/pyproject.toml` and `ml/uv.lock` belong to the project in `ml/`, which holds the model conversion (L110). Nothing on this page changes them. The commands for that project are in `ml/README.md`, and they use its own lock and environment. `test_lock_is_separate_from_l110` in `ml/training/tests/test_training_env.py` fails if the two projects share a lock or a project file, if either declares a uv workspace, or if a source of the training project reaches `ml/`.

## The three commands

Run them from `ml/training/`. Install once, then run. After a change of `pyproject.toml`, lock and install again. Comments in the code use the short names F-T2 and F-T3.

**F-T1, lock (needs the network).** It creates or updates `uv.lock`.

```
uv lock
```

**F-T2, install (needs the network).** It installs what the lock pins. `--locked` makes it fail if the lock is out of date with `pyproject.toml`.

```
uv sync --locked
```

**F-T3, run (offline).** It runs a command in the training environment. `--offline` keeps uv off the network, and `HF_HUB_OFFLINE=1` does the same for the Hugging Face libraries.

```
HF_HUB_OFFLINE=1 uv run --locked --offline <command>
```

For the tests, the command is `pytest -p no:cacheprovider`.

- uv puts the environment into `ml/training/.venv`, which git ignores. To keep it elsewhere, set `UV_PROJECT_ENVIRONMENT` to another directory for all three commands.
- The commands are written for a Linux shell. On Ubuntu, CI installs from the lock and runs the tests; it does not run `uv lock` and does not pass `--offline`. The three commands have also been used in Ubuntu 24.04 under WSL.

## What the tests check

`ml/training/tests/test_training_env.py` runs with the network blocked. The number is the one in the names of the tests, such as `test_ac2_...`.

| Number | Check |
|---|---|
| 2 | The same seed and size give byte-identical output, and a different seed gives different output. The settings pin the seed. |
| 3 | The generator and the settings loader open no path outside `ml/training/` and the test's own folder. An audit hook records each open, and a case that must fail shows that the check works. |
| 4 | The network block raises on a connect. |
| 5 | CPU torch imports. The model class named in the settings loads its configuration offline, with no weights. The model's path in the settings is relative to `ml/`. |
| 9 | The lock and the project file are separate from those of `ml/`. Pairs that aren't separate fail. |

## In CI

The job `python-checks` installs this project from its lock and runs its tests. It always does so on a push to `dev` or `main` and on a manual start. On a pull request it does so if `ml/` or the workflow file changes, or if it can't tell. It leaves out check 5, which needs the local model files. Other tests that need these files skip there, and the log lists them.
