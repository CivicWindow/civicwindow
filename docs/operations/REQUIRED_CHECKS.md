# Required checks

One ruleset, `pull-requests`, on `dev` and `main`, requires six status checks on a pull request into either branch. Each check name is the name of a job in a workflow file.

| Check name | Workflow file | What the job runs |
|---|---|---|
| `commit-messages` | [`repo-checks.yml`](../../.github/workflows/repo-checks.yml) | the closing-keyword rule on the commit messages |
| `secret-scan` | [`secret-scan.yml`](../../.github/workflows/secret-scan.yml) | Gitleaks on the commit history and the working tree |
| `python-checks` | [`python.yml`](../../.github/workflows/python.yml) | the lock file check, Ruff, pytest and the KDoc check of the covered Kotlin folders |
| `android-build` | [`android.yml`](../../.github/workflows/android.yml) | the debug build and the device-test build |
| `android-unit-tests` | [`android.yml`](../../.github/workflows/android.yml) | the unit tests and the coverage report |
| `android-static-analysis` | [`android.yml`](../../.github/workflows/android.yml) | ktlint and Android Lint |

`repo-checks.yml` also runs `commit-format`. It is advisory and is not a required check.

**When they run.** All four workflow files run on a pull request into `dev` or `main`, on a push to `dev` or `main`, and when started by hand. `python.yml` also runs on a pull request into `role/ai-ml` or `role/data-platform`, so `python-checks` shows there. No other workflow runs on a pull request into a role branch (`role/*`). Before you open such a pull request, run the commands for your area on your own machine ([development environment](DEV_ENVIRONMENT.md#first-build-test-and-check-commands)).

**When a job is renamed or removed.** The ruleset lists the checks by name. Change the ruleset and this table in the same piece of work.
