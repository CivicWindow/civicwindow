# ML validation

**Status:** In development. pytest runs the tests, and the Python job in CI has run and passed.

Keep taxonomy, preprocessing, model compatibility and evaluation checks here once real inputs exist. Test substitutes must be labeled. Tests of the corpus, labelling, relevance and model manifest code are here already.

## What exists

The table shows the two tests of `test_environment.py`. The other test files of this folder aren't listed.

| File | What it checks | Fails when |
|---|---|---|
| [`test_environment.py`](test_environment.py) | `test_interpreter_is_python_3_12` | the interpreter running the tests is not Python 3.12 |
| [`test_environment.py`](test_environment.py) | `test_pyproject_allows_only_python_3_12` | `requires-python` in [`../pyproject.toml`](../pyproject.toml) admits another minor version |

A green test is evidence only for the property it would fail under a prohibited behavior ([validation strategy](../../docs/testing/TEST_STRATEGY.md)). Each test here names that behavior in its docstring. Every public test function has a docstring ([PEP 257](https://peps.python.org/pep-0257/)).

## Run the tests

Run from the `ml` folder, on Windows 10 or 11 with PowerShell 7 (the full set of commands, and the setup, are in [`../README.md`](../README.md)). The command has been run on Windows, and the Python job in CI runs pytest too:

```powershell
uv run pytest
```

pytest finds the tests through `testpaths` in [`../pyproject.toml`](../pyproject.toml) and names files `test_*.py` ([pytest: conventions for test discovery](https://docs.pytest.org/en/stable/explanation/goodpractices.html)).

Enforcement: the `python-checks` job of CI runs pytest and Ruff.
