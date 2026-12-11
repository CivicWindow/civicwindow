# L116a: the training environment and its own lock

This note covers how to lock, sync and run the ML training environment at `ml/training/`. It comes from T-024 (W3-15, L116(a)).

## Placeholders

This note writes no host path. It uses two placeholders instead:

- **`<repo>`:** the clone root as WSL sees it, in its `/mnt/<drive>/...` form.
- **`<wsl-home>`:** the WSL user's home folder (`$HOME` inside Ubuntu-24.04).

Replace each placeholder with its value, and the commands below then match the forms character for character.

## What it is

- **Its own project:** `ml/training/` is a standalone uv project, named `civicwindow-ml-training` in `ml/training/pyproject.toml`.
- **Its own lock and environment:** the lock is `ml/training/uv.lock`, and the environment is `<wsl-home>/.venvs/civicwindow-ml-training` (WSL, Ubuntu-24.04).
- **Its libraries:** CPU torch, taken from the PyTorch CPU index, and transformers. pytest is in the `dev` group.
- **Not a workspace member:** `ml/training/pyproject.toml` declares no `[tool.uv.workspace]`, and `ml/pyproject.toml` declares none that names it. The training project has no path or workspace source that reaches `ml/`.
- **The data is synthetic only.** `ml/training/synthetic.py` builds the set from fixed word lists and reads no file. `ml/training/config_dryrun.toml` takes the output directory as an argument (`--out`), with no default inside the clone.

## L110's files are not touched

`ml/pyproject.toml` and `ml/uv.lock` belong to L110, the model conversion work. Nothing in this environment changes them. No lock, sync or run form here points at `ml/`.

- **The permanent check:** `test_lock_is_separate_from_l110` in `ml/training/tests/test_training_env.py` fails if the two projects share a lock or pyproject file, or if either declares a uv workspace.
- **During the W3-15 run:** the sha256 of both L110 files is recorded before and after each step (T-024 AC-10).

## The three forms

Each form runs uv in WSL with `--directory` set to `ml/training` and `UV_PROJECT_ENVIRONMENT` set to the training environment. Each is written here exactly as T-024 (section "uv forms") gives it. A call must match its form character for character.

**F-T1, lock (networked).** It creates or updates `ml/training/uv.lock`.

```
PowerShell(wsl.exe -d Ubuntu-24.04 -- env HF_HUB_OFFLINE=1 UV_PROJECT_ENVIRONMENT=<wsl-home>/.venvs/civicwindow-ml-training UV_PYTHON_DOWNLOADS=never <wsl-home>/.local/bin/uv --directory <repo>/ml/training lock)
```

**F-T2, sync (networked).** It installs exactly what the lock pins. `--locked` makes it fail if the lock is out of date with `pyproject.toml`.

```
PowerShell(wsl.exe -d Ubuntu-24.04 -- env HF_HUB_OFFLINE=1 UV_PROJECT_ENVIRONMENT=<wsl-home>/.venvs/civicwindow-ml-training UV_PYTHON_DOWNLOADS=never <wsl-home>/.local/bin/uv --directory <repo>/ml/training sync --locked)
```

**F-T3, run (offline).** It runs a command in the training environment with no network. The `*` is the command.

```
PowerShell(wsl.exe -d Ubuntu-24.04 -- env HF_HUB_OFFLINE=1 UV_PROJECT_ENVIRONMENT=<wsl-home>/.venvs/civicwindow-ml-training UV_PYTHON_DOWNLOADS=never <wsl-home>/.local/bin/uv --directory <repo>/ml/training run --locked --offline *)
```

For the tests, the `*` is `pytest -p no:cacheprovider tests/test_training_env.py`.

## Order of use

1. **Lock:** run F-T1. It writes `ml/training/uv.lock`.
2. **Sync:** run F-T2. A second F-T2 run must also exit 0 and leave the lock's sha256 unchanged, which shows the lock is current (T-024 AC-1).
3. **Test:** run F-T3 with the pytest command above.

## Never use these on `ml/training`

- **The L110 forms:** the lock, sync and run forms for `ml/` are never used on `ml/training`. They fix `--directory` to `ml` and the environment to L110's `civicwindow-ml`, so using them here would change L110's lock or environment.
- **No uv option in a `*`:** no uv option, such as `--project` or `--directory`, goes into a form's `*`.
- **A refused form is not routed around.** The refusal is pasted word for word and the run stops.

## What the tests check

`ml/training/tests/test_training_env.py` runs with every socket connect and name lookup blocked.

| Check | T-024 AC |
|---|---|
| The same seed and size give byte-identical output, and a different seed gives different output. The config pins the seed. | AC-2 |
| The generator and the config loader open no path outside `ml/training/` and the test's tmp folder. An audit hook records each open, and a known-bad case proves the check trips. | AC-3 |
| The network block raises on a connect. | AC-4 |
| CPU torch imports. The model class named in the config loads its config only, offline, with no weights. Paths resolve from `ml/`. | AC-5 |
| The training lock and pyproject are separate from L110's, and neither file has a workspace table. No source joins `ml/`. Known-bad pairs fail. | AC-9 |

## Not covered here

- **CI:** whether CI runs `ml/training/tests` in the training environment is for W3-31, the PR, to state (T-024 N-3).
- **The dry run:** W3-15b's training dry run and its output path are in W3-15b's ticket.
