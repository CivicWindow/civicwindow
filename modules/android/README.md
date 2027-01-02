# Android/Product subsystem

**Status:** Ownership map. Five build modules exist: `discovery`, with a home screen that shows the app name, and `interests`, `jurisdictions`, `evidence` and `evidence-export`, whose READMEs say what each holds. `notifications` and `onboarding` have no code and no build file yet.

**Owned areas:** `app/ and modules/android/`. Native Android composition, onboarding, jurisdiction and interest selection, discovery, evidence inspection, notifications and export.

Every lead receives the complete shared `governance/`, `schemas/`, `contracts/` and `docs/` foundation. This role uses its own source, tests, declared tooling and pinned accepted cross-role dependencies. A proposed feature folder does not establish a separately buildable module.

See [architecture](ARCHITECTURE.md) and [testing](TESTING.md) for the intended boundary and evidence. Actual module manifests are added after interfaces and build boundaries are defined.
