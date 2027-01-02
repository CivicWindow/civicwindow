# CivicWindow workspace and source layout

**Status:** Current physical mapping and Git design. The repository is published ([GitHub setup](../operations/GITHUB_SETUP.md)); this file is not evidence of working role builds.

The CivicWindow source root is this repository's root. Its source directories live directly here.

The full shared foundation is `governance/`, `schemas/`, `contracts/`, and `docs/`. Role areas are `modules/ai/` and `ml/` for AI/ML; `app/` and `modules/android/` for Android/Product; `modules/data/` and `connectors/` for Data/Platform. `role-configs/`, `build-logic/`, and `gradle/` provide the shared build support (CI builds with `build-logic/` and `gradle/`; it runs no role build); `tests/` provides future shared validation support; `scripts/validation/` holds the commit message check and the KDoc check, which CI runs. `dist/` is local generated output.

One Git repository holds the complete source. Its permanent branches are `main`, `dev`, `role/ai-ml`, `role/android`, and `role/data-platform`. Developers use separate local clones or linked worktrees outside this canonical source root, each with a focused sparse view plus the full shared foundation and all declared build prerequisites. These working copies are not separately published products.

The older v0.6 outer-container drawing differs from this present staging arrangement. The v0.7 proposal records the physical mapping explicitly while retaining the one-repository and three-role architecture. The role build files (project lists) and the convention plugins in `build-logic/` are written; the exact sparse checkout paths and the remaining build rules, among them detekt and the Gradle dependency lock files, are still open.
