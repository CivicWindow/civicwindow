# Source tree and status

**Current root:** This repository's root is the one source tree being constructed. It is published on GitHub with the branches `main`, `dev` and the three role branches (see [GitHub setup](../operations/GITHUB_SETUP.md)).

```text
CivicWindow/                         Current single source root
├── .github/                         Issue, review and CI controls (the CI workflows run on every pull request into dev and main)
├── governance/                      Shared policies for every role
├── schemas/                         Shared versioned data definitions (civic record, ML results)
├── contracts/                       Shared code interfaces (contract pages; Kotlin only for the ML results and the vector index)
├── docs/                            Shared product, design, technical, operations
├── role-configs/                    Role build files, one per role
├── app/                             Android host, minimal first screen
├── modules/
│   ├── ai/                          Classifier, matcher, inference runtime
│   ├── android/                     Seven product feature areas
│   └── data/                        Four source/platform feature areas
├── ml/                              Development-time AI/ML assets
├── connectors/                      Source registry, fixtures and checks
├── tests/                           Cross-role and workflow checks
├── scripts/                         Validation checks; PowerShell controls planned
├── build-logic/                     Build conventions
├── gradle/                          Pinned build inputs (wrapper files checked in; no Gradle dependency lock file yet)
└── dist/                            Local generated output; excluded from Git
```

The 14 feature areas are already represented as directories. Every feature has `src/main` and `src/test`; Android areas also have `src/androidTest`. The Android app has the same three source/test tiers. `contracts/src/main/kotlin/org/civicwindow/contracts` and `contracts/src/test` reserve the common interface locations. These locations contain directory markers only until approved code and tests exist; `app/` and `modules/android/discovery/` (a first minimal source), `modules/ai/inference-runtime/`, `modules/ai/civic-classifier/`, `modules/ai/semantic-matcher/`, the four modules in `modules/data/`, `contracts/src/main` and `contracts/src/test` already hold code or tests.

| Layer | Present now | Still required to make it operational |
|---|---|---|
| Shared rules and project overview | Initial meaningful Markdown documents | Ratification and owner review |
| Schemas and Kotlin contracts | Schemas for the civic record and the ML results; the contract pages [civic record](../../contracts/civic_record_contract.md), [interest profile](../../contracts/interest_profile_contract.md) and [ML result](../../contracts/ml_result_contract.md), each with its status in its status line; Kotlin only for the ML results and the vector index | Agreed fields, interface behavior, versions and validation |
| Role environments | Ownership and process documentation; the `.properties` role files in `role-configs/` (project lists) | The rest of each role profile (owned source, tools, check commands), accepted inputs, clean-checkout proof |
| Feature areas | 14 definitions and source directories; `discovery` (minimal), `inference-runtime`, `civic-classifier`, `semantic-matcher` and the four data modules have source, tests and a build file | Code, module manifests, tests and accepted dependencies |
| Git collaboration | The published repository with its branch rules and review controls; GitHub issues and the organization Project as the tracker; the CI workflows in `.github/workflows/` | Role views: the recorded sparse checkout paths of each role (see the [worktree guide](../operations/WORKTREE_GUIDE.md)) |
| Release and distribution | Process documentation, local `dist/` | Real candidate manifest, builds, checks, hashes and retained artifacts |
| Faculty cloud folder | Mapping described in planning | Chosen service, approved snapshots, sharing and submitted link |

**Directory marker policy:** `.gitkeep` may appear only in an otherwise empty planned leaf. It preserves a directory when the repository is created and is never implementation, a test, an approval or evidence of a build. `dist/` intentionally has no tracked marker because it is generated output. Empty JSON schemas and scripts are deliberately absent until their actual inputs and behavior are decided. The CI workflows in `.github/workflows/` are not empty: each runs real commands, on every pull request into `dev` and `main`.

The external `CivicWindow_Blueprint_v0.7.md` proposal is kept in the COS359 planning workspace, outside this source root; this file records the current physical mapping without copying that candidate into project authority. The older v0.6 drawing retains its original form in that workspace. Reconcile and approve future design changes there before treating them as implemented here.
