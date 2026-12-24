# Evaluation

**Status:** `relevance/` holds the provisional interests, the command that writes the pairs, the judging sheet, the judgment checker, the ranking command for matcher relevance, and the commands for the two id lists, the judge records, the public pairs file and the owner's sheet. See `docs/ai-ml/L118_labelling-guide.md`. No run on real records exists yet. The harness for the topic classifier is here too. Its tests are in `ml/tests`. It has not scored a model on the held-out records yet.

Future checks must cover representative jurisdictions, error types, calibration, regressions and on-device limits against agreed acceptance thresholds.

## The topic classifier

`harness.py` scores one classifier in one round. A round file fixes the label file, the split, the record texts and the model weights, each with its SHA-256, and the threshold, the topics and the settings, all before the run. [`rounds/example_round.toml`](rounds/example_round.toml) shows each key that a round must have.

**The call,** from `ml/training`: `uv run --locked --offline python ../evaluation/harness.py --round <round file> --lane <lane file> --out <new folder>`. This call has not been run yet. The tests give `--round`, `--lane` and `--out` to the program's `main` function; no test starts the script. A lane file is a TOML file with the limits and the plan of a run: `gpu`, `cpu_socket`, `memory_cap_gb`, `start_utc`, `hard_time_limit_min`, `stop_rule` and `run_plan`.

- **It reads** local files only and opens no network connection. The model runs in the environment of `ml/training`.
- **It writes** `results.csv` (every figure, one a row), `summary.md` and `provenance.json` into the folder given with `--out`. None of them holds a record's id, title or labels.
- **The figures:** precision, recall and F1 for each topic, macro and micro F1, precision and recall over all topics, the share of results below the threshold, and `rows_without_topic`, the count of records with no topic at or above it. Those of each topic and the two F1 means come from `score()` in `ml/training/score.py`, as in validation; the harness works out the others as `threshold_table` there does.
- **The held-out records** are scored only when each of them has a second answer, and for one round only. That answer is to be a person's, given without seeing the existing label. The harness cannot check who gave it or what they saw. It writes a note beside the split file. The same round file may run again, to show the same figures; another one is refused while that note stands there.
- **A repeat** needs the same commit, the same device and the same checkpoint folder. The harness does not hold a repeat to them: it writes `code_commit` down without comparing it with the code that runs, it takes the device from the lane file, and of a checkpoint folder it compares the hash of `model.safetensors` only. It pins no hash for the list of validation records.
- **The label error,** the share of held-out records for which that second answer differed from the label file, stands beside the figures with its 95% Wilson interval. It stops nothing.
- **Exit codes:** 0 complete; 1 a run failed or the round stopped itself; 2 a check refused the round, or the call's options are wrong; 3 any other error.
