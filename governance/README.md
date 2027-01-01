# Shared engineering foundation

Every AI/ML, Android/Product and Data/Platform working copy receives this entire directory. Documents here describe rules across all three roles. This is written guidance; the checks that run, and the protection of `dev` and `main`, are in [required checks](../docs/operations/REQUIRED_CHECKS.md) and the [GitHub setup](../docs/operations/GITHUB_SETUP.md).

| Document | Responsibility | Status |
|---|---|---|
| `BRANCHING_POLICY.md` | Branch baselines and ticket isolation | See the document's own state line |
| `INTEGRATION_POLICY.md` | Exact candidate selection and review | See the document's own state line |
| `MODULE_STANDARD.md` | Module interfaces, dependencies and evidence | See the document's own state line |
| `SCHEMA_VERSIONING.md` | Compatibility, migration and affected-role review | See the document's own state line |
| `DEFINITION_OF_DONE.md` | Role acceptance, integration and release states | Concrete: the table names how each state is checked and what has not run yet |
| `ARTIFACT_POLICY.md` | Immutable identity and retention | See the document's own state line |
| `SECURITY_POLICY.md` | Credentials, data and authority | See the document's own state line |
| [`CODING_STANDARDS.md`](CODING_STANDARDS.md) | Shared coding rules, each paired with its check; adding a tool, package or dependency | Concrete: the decision record, tool and command for Kotlin, Android, Python and Gradle. The State column says which checks run in CI |
| [`STYLE_GUIDE.md`](STYLE_GUIDE.md) | Shared conventions and naming | Concrete: it links the formatter and naming decisions. The checks run in CI |
| `DOCUMENTATION_STANDARD.md` | Shared conventions for maintained documents | Concrete: the code-comment rule and the model and dataset record lists are added; the Python docstring check runs in the `python-checks` job, and the Kotlin comment rule has a check for the folders CI gives it, and review for the rest |

Shared changes later enter a reviewed integration baseline and reach roles through explicit updates that preserve unfinished work. Keep one authoritative copy of each rule.

**Conventions.** Decisions are recorded as [architecture decision records](../docs/adr/README.md). The commit, version, changelog, conduct and secrets conventions are listed in [CONTRIBUTING.md](../CONTRIBUTING.md). They follow named industry standards and apply the same way to every module and branch.

Enforcement: checked in pull-request review; the `commit-messages` and `commit-format` jobs check commit messages in continuous integration. The checks that each concrete document names run in the CI jobs listed in the [workflows README](../.github/workflows/README.md), as far as a job runs them; no job runs the role build or a test on a device.
