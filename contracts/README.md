# Shared code contracts

**Status:** No Kotlin interfaces are implemented. The build project exists (`build.gradle.kts`, with no code under `src/main` by design), and CI runs its test task and ktlint check for `dev` and `main`. Every role will receive this directory.

A contract must be reviewed by its producer and consumers before implementation. Define input and output behavior, nullability, errors, versioning, evidence provenance, and offline behavior. Tie the implementation to approved schemas and test it with producer and consumer fixtures. Focused role tests can use explicit substitutes; integration must use selected real implementations.

See [schema governance](../governance/SCHEMA_VERSIONING.md) and [interface planning](../docs/api-contracts/README.md).
