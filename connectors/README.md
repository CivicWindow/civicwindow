# Source connector support

**Status:** One validation script, `validate_legistar.py`, with offline tests. Its live run of 2026-12-01 (stamp `20261201T033943Z`) succeeded; an earlier run failed. Results are in `docs/data/LEGISTAR_SOURCE_TERMS.md`. No runtime connector is implemented.

Data/Platform owns source registration, approved fixtures and connector checks here. Runtime modules live in modules/data/. Every external record needs source identity, jurisdiction and evidence provenance.

## Legistar source validation

`validate_legistar.py` checks whether the Legistar Web API gives repeatable retrieval without a token for two municipalities. It probes seven candidates in a fixed order, saves the source pages, retrieves at least 50 matters twice for each of the first two that answer, checks one stored link per city and shows that a timeout is handled. It uses only the standard library.

The addresses, field names, query parameters, response shape and link form in it began as assumptions, and the code comments still mark them "unverified". `docs/data/LEGISTAR_SOURCE_TERMS.md` records what the live run showed. The script fails with a named failure when a response doesn't match them. The offline tests use made-up responses with the same assumed shape, so they show nothing about the real service.

### Run

A live run makes network requests. It is started by a person, after the script has been reviewed, and never through a test or lint tool. Run it with Python and give one folder **outside the repository** for the saved pages:

    python -I -B connectors/validate_legistar.py --pages-dir <folder outside the repository>

One run saves the source pages and then retrieves matters straight after, before anyone has read them. It looks for a terms link on the API's Help page. With one such link it saves the terms page. With none it records the status "no terms of use found" and the evidence for it in `run_report.json`, and saves the API's Examples page instead. With more than one it stops before retrieval. Exit code 0 means every check passed.

### Outputs

| Path | Content | Committed |
|---|---|---|
| `docs/data/L323_sources/<stamp>/sources.json` | Address, time, status, size, sha256 and file name of each saved page | yes |
| `docs/data/L323_run/<stamp>/` `run_report.json`, `probe.json`, every `run_summary.json`, every `ids.txt` | Results, source IDs and hashes | yes |
| `docs/data/L323_run/<stamp>/<client>/<run>/matters.jsonl` | Municipality, source ID, source link and retrieval time of each matter | no: held on disk |
| `<folder>/<stamp>/pages/` | The whole saved pages | no: outside the repository |

### Offline tests

`tests/test_validate_legistar.py` blocks network connections and makes no live call.

    pytest -p no:cacheprovider connectors/tests/test_validate_legistar.py
