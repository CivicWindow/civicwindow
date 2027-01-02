# Shared code contracts

**Status:** The Kotlin form of the ML result contract v0.1 and the vector index interface are in `src/main/kotlin`, with tests in `src/test/kotlin`; the other contracts have no Kotlin form. The build project exists (`build.gradle.kts`), and CI runs its test task and ktlint check for `dev` and `main`. Every role will receive this directory.

A contract must be reviewed by its producer and consumers before implementation. Define input and output behavior, nullability, errors, versioning, evidence provenance, and offline behavior. Tie the implementation to approved schemas and test it with producer and consumer fixtures. Focused role tests can use explicit substitutes; integration must use selected real implementations.

See [schema governance](../governance/SCHEMA_VERSIONING.md) and [interface planning](../docs/api-contracts/README.md).
