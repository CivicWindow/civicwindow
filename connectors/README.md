# Source connector support

**Status:** Three validation scripts with offline tests: `validate_legistar.py`, `validate_openstates.py` (ticket L325) and `validate_agenda_source.py` (ticket L324). The Legistar live run of 2026-12-01 (stamp `20261201T033943Z`) succeeded; an earlier run failed. Its results are in `docs/data/LEGISTAR_SOURCE_TERMS.md`. The agenda script ran twice against houstontx.gov on 2026-12-10 (stamps `20261210T030008Z` and `20261210T030049Z`), and both runs succeeded. Its results are in `docs/data/AGENDA_SOURCE_TERMS.md`. No runtime connector is implemented. A draft civic record schema and its offline checker, `check_civic_record.py`, are here (ticket L327); the schema is not approved until the other two leads review it.

A reference model of the Legistar connector's rules, `legistar_connector_model.py`, with synthetic reply shapes and a draft registry entry format, is here too (ticket L328); it is a model, not the connector.

**Also here (ticket L325):** `validate_openstates.py`, a validation script for the Open States API and bulk data, with offline tests. Its two recorded runs against the Open States API on 2026-12-09 (stamps `20261209T165752Z` and `20261209T170040Z`) succeeded; two runs of an earlier version that day failed. Its results are in `docs/data/OPENSTATES_SOURCE_NOTES.md`.

Data/Platform owns source registration, approved fixtures and connector checks here. Runtime modules live in modules/data/. Every external record needs source identity, jurisdiction and evidence provenance.

## Legistar source validation

`validate_legistar.py` checks whether the Legistar Web API gives repeatable retrieval without a token for two municipalities. It probes 11 candidates in a fixed order, saves the source pages, retrieves at least 50 matters twice for each of the first two that answer, checks one stored link per city and shows that a timeout is handled. It uses only the standard library. New York City (`nyc`) is not a candidate: its probe answered 403 with no token. It is the first candidate for a later phase that works with cities needing a token (owner, 2026-12-11). The owner-verified `occompt` (Orange County, FL (Comptroller)) takes its place and `seminolecountyfl` (Seminole County, FL) is added (owner, 2026-12-11).

The addresses, field names, query parameters, response shape and link form in it began as assumptions, and the code comments still mark them "unverified". `docs/data/LEGISTAR_SOURCE_TERMS.md` records what the live run showed. The script fails with a named failure when a response doesn't match them. The offline tests use made-up responses with the same assumed shape, so they show nothing about the real service.

### Run

A live run makes network requests. It is started by a person, after the script has been reviewed, and never through a test or lint tool. Run it with Python and give one folder **outside the repository** for the saved pages:

    python -I -B connectors/validate_legistar.py --pages-dir <folder outside the repository>

One run saves the source pages and then retrieves matters straight after, before anyone has read them. It looks for a terms link on the API's Help page. With one such link it saves the terms page. With none it records the status "no terms of use found" and the evidence for it in `run_report.json`, and saves the API's Examples page instead. With more than one it stops before retrieval. Exit code 0 means every check passed.

With `--client <id>` added twice (ticket L361), a run probes only those two candidates, in the order given, instead of all 11, and both must answer. After the owner's browser check of 2026-12-10 (BL-PRJ-021), ticket L361 renamed Atlanta's client to `atlantaga`, replaced `raleighnc` with Wake County's client, `wake`, for Raleigh, and added the owner-verified `harriscountytx`, `houstonisd` and `miamidade`. Each id is one of the script's candidates and the two differ; anything else is refused before any request. Without `--client` the run is as described above.

    python -I -B connectors/validate_legistar.py --pages-dir <folder outside the repository> --client <id> --client <id>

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

## Civic record checker

`check_civic_record.py` checks record files against `schemas/civic_record/civic_record.schema.json`. It reads files only, makes no network, environment, key or write call, and uses only the standard library. It supports a declared subset of JSON Schema keywords and fails with a named reason on any other keyword. The record's fields, the link rule and the contract are in `contracts/civic_record_contract.md` and `docs/api-contracts/civic_record.md`.

    python -I -B connectors/check_civic_record.py --schema schemas/civic_record/civic_record.schema.json <record files>

Exit code 0 means the schema is usable and every record file passes. Its offline tests, `tests/test_check_civic_record.py`, use only synthetic examples under `schemas/civic_record/examples/`, so they show nothing about a real source. Run them with uv from the clone (`<clone>` is the folder of your clone):

    uv --directory <clone>/ml run --locked pytest -p no:cacheprovider <clone>/connectors/tests/test_check_civic_record.py

## Legistar connector model

`legistar_connector_model.py` is a Python model of the rules the Legistar connector keeps: how a matter maps to a civic record, how a list is paged, which failures are retried and which are not, and the name of each failure. It is a model of the stated rules, not the connector: the connector is Kotlin in `modules/data/legistar`. It reads replies handed to it, so it makes no network call, and it uses only the standard library. The registry entry format is in `registry/legistar_registry_format.md`, with one synthetic example. The approved municipalities are the one list in `registry/legistar_approved_municipalities.json`, which holds the supported Legistar rows of ADR 0010 and is not final until ADR 0010 is Accepted. The synthetic reply shapes are `fixtures/legistar_connector_*.json`. No file here is a real record, and no file but that list names a municipality for the connector, and a pass of the tests shows nothing about the real service. Run the tests with uv from the clone (`<clone>` is the folder of your clone):

    uv --directory <clone>/ml run --locked pytest -p no:cacheprovider <clone>/connectors/tests/test_legistar_connector_model.py

## Open States source validation

`validate_openstates.py` checks a bulk file the owner downloaded, retrieves 50 bills of one state's session through the API and compares ten of them with the bulk rows. It uses only the standard library. The bulk file's columns are mapped in the script; the mapping is in `docs/data/OPENSTATES_SOURCE_NOTES.md` under "Field mapping".

### Run

A live run needs the owner's own API key, in the environment variable `OPENSTATES_API_KEY`, and is started by the owner only, after review. Never put the key in a file or on a command line. Both paths are **outside the repository**:

    python -I -B connectors/validate_openstates.py --bulk-file <bulk zip> --out-dir <folder>

The same command with `--compare <stamp> <stamp>` compares two runs' identifiers without the key and without a request. Exit code 0 means 50 bills were retrieved, the ten samples were compared or listed as missing and every output was written. Outputs go to `docs/data/L325_run/<stamp>/`; raw answers and sample values stay under `<folder>`. Notes: `docs/data/OPENSTATES_SOURCE_NOTES.md`.

Offline tests, with a made-up key and no network: `tests/test_validate_openstates.py`.

## Agenda source validation

`validate_agenda_source.py` checks whether Houston's PDF agenda archive gives repeatable retrieval without a token. It reads the `robots.txt` of each of the two hosts and the site's privacy page, saves the archive index, picks 20 agenda PDFs by a fixed rule, downloads them, extracts their text with `pypdf` and writes hashes, counts and a manifest. A scanned PDF with no text is listed `needs_ocr` and not counted. A PDF whose text cannot be read stays among the 20 as `extraction_failed`, and the run report notes how many. It uses the standard library, and `pypdf` is imported only inside the extraction function. `pypdf` comes in through the `connectors` extra (L141, #164), not through this ticket. Results and terms are in `docs/data/AGENDA_SOURCE_TERMS.md`.

A live run makes network requests. It is started by a person, after the script has been reviewed, and never through a test or lint tool. Give one folder **outside the repository**:

    uv --directory <clone>/ml run --locked --extra connectors python -I -B <clone>/connectors/validate_agenda_source.py --out-dir <folder outside the repository>

`--compare <stampA> <stampB>` compares two finished runs from their manifests and makes no network call; `--out-dir` is still required with it. Exit code 0 means the pages were saved, 20 agendas were counted, each has a text file and no address was refused. A stamp folder that already exists ends the run with exit code 1; no earlier run's files are replaced, and it is tested.

| Path | Content | Committed |
|---|---|---|
| `docs/data/L324_sources/<stamp>/sources.json` | Address, time, status, size, sha256 and file name of each saved page | yes |
| `docs/data/L324_run/<stamp>/` `run_report.json`, `manifest.json` | Results, counts and one row of hashes per agenda | yes |
| `docs/data/L324_run/compare_<stampA>_<stampB>.json` | The comparison of two runs | yes |
| `<folder>/<stamp>/pages/`, `pdf/`, `text/` | The saved pages, the raw PDFs and the extracted text | no: outside the repository |

The offline tests use made-up pages and documents and make no network call. `tests/test_validate_agenda_source.py` needs no extra. `tests/test_validate_agenda_extraction.py` needs `pypdf`, from the `connectors` extra: without it five of its six tests fail with `pypdf_missing`. Continuous integration installs the extra.

    uv --directory <clone>/ml run --locked pytest -p no:cacheprovider <clone>/connectors/tests/test_validate_agenda_source.py
    uv --directory <clone>/ml run --locked --extra connectors pytest -p no:cacheprovider <clone>/connectors/tests/test_validate_agenda_extraction.py
