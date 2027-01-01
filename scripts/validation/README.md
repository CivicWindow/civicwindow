# Validation scripts

**Status:** Proposed; two checks exist, the commit-message check and the KDoc check. Both run in CI.

The commit-message check is [`check_commit_messages.py`](check_commit_messages.py), with its tests in [`tests/`](tests/test_check_commit_messages.py). It reads the commits of a range and applies one of two rule groups, `--rule closing-keyword` (required) or `--rule format` (advisory), then the commit before the range and the last commit of the range. It uses the standard library only. The workflows README lists the command and the exit codes ([`.github/workflows/README.md`](../../.github/workflows/README.md)).

The KDoc check is [`check_kdoc.py`](check_kdoc.py), with its tests in [`tests/`](tests/test_check_kdoc.py). It reads the Kotlin files (`.kt`, `.kts`) of the folders it is given and prints each public class or function without a KDoc comment. It covers the folders that the `python-checks` job gives it; the script names the others. It uses the standard library only.

Future checks must validate real contracts, modules, schema versions, candidate identity and artifact integrity with explicit failure on missing inputs.

Enforcement: the `commit-messages` and `commit-format` jobs of CI run the commit-message check, and the `python-checks` job runs the KDoc check and the tests of both. [Required checks](../../docs/operations/REQUIRED_CHECKS.md) says when they run.
